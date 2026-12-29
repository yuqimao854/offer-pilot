"""OfferPilot FastAPI 入口：初始化应用并注册所有 API 路由。"""

import json
import os
from collections import Counter

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from openai import AsyncOpenAI
from pydantic import ValidationError

from db import is_db_configured
from agent import MemoryStore, run_interview_agent, stream_interview_agent
from prompts import DEFAULT_INTERVIEW_BANK, build_analyze_prompt, build_interview_prompt
from rag import SimpleKnowledgeBase
from schemas import AnalyzeRequest as AnalyzeRequest, InterviewRequest, KBDocumentRequest, MatchReport

# ============== 应用初始化 ==============
load_dotenv()

app = FastAPI(title="OfferPilot API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

client = AsyncOpenAI(
    api_key=os.getenv("LLM_API_KEY"),
    base_url=os.getenv("LLM_BASE_URL"),
)
MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

# ============== M3 & M4: 初始化知识库与长期记忆 ==============
kb = SimpleKnowledgeBase()
memory = MemoryStore()
# 仅在知识库为空时写入默认面经，避免重启后重复插入
if not kb.chunks:
    # 默认面经按主题分段入库，避免不同主题混在同一个片段里影响检索
    for section in DEFAULT_INTERVIEW_BANK.split("\n\n"):
        section = section.strip()
        if section:
            title = section.split("】")[0].lstrip("【")
            kb.add_document(title, section)


# ============== 健康检查 ==============
@app.get("/health")
async def health():
    return {
        "status": "ok",
        "kb_chunks": len(kb.chunks),
        "memory_scores": len(memory.get_records()),
        "storage": "supabase-pgvector" if is_db_configured() else "local-memory",
    }


# ============== M3: 知识库接口 ==============
@app.get("/api/kb/docs")
async def list_kb_docs():
    counts = Counter(chunk.doc_name for chunk in kb.chunks)
    docs = [{"doc_name": name, "chunks": count} for name, count in counts.items()]
    return {"total_chunks": len(kb.chunks), "docs": docs}


@app.post("/api/kb/docs")
async def add_kb_doc(req: KBDocumentRequest):
    chunks_added = kb.add_document(req.doc_name.strip(), req.content.strip())
    return {
        "doc_name": req.doc_name.strip(),
        "chunks_added": chunks_added,
        "total_chunks": len(kb.chunks),
    }


# ============== M4: 长期记忆评分接口 ==============
@app.get("/api/memory/scores")
async def get_memory_scores():
    return {"scores": memory.get_records()}


@app.delete("/api/memory/scores")
async def clear_memory_scores():
    memory.clear()
    return {"status": "cleared"}


# ============== M1: 简历匹配分析接口 ==============
@app.post("/api/analyze", response_model=MatchReport)
async def analyze_resume(req: AnalyzeRequest):
    system_prompt, user_prompt = build_analyze_prompt(req)

    last_error = ""
    for _ in range(3):
        try:
            resp = await client.chat.completions.create(
                model=MODEL,
                temperature=0.2,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            raw = resp.choices[0].message.content or "{}"
            return MatchReport.model_validate_json(raw)
        except (ValidationError, json.JSONDecodeError) as exc:
            last_error = str(exc)
            continue
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"LLM 调用失败: {exc}") from exc

    raise HTTPException(status_code=502, detail=f"模型输出多次未通过 Schema 校验: {last_error}")


# ============== M2 + M3: 流式模拟面试接口 ==============
@app.post("/api/interview/stream")
async def interview_stream(req: InterviewRequest):
    last_user_msg = next(
        (m.content for m in reversed(req.messages) if m.role == "user"),
        "",
    )
    search_query = last_user_msg.strip() or req.jd

    hits = kb.search(search_query, top_k=2) if req.use_rag else []
    sources_payload = [
        {
            "source": f"{chunk.doc_name}#{chunk.chunk_id}",
            "score": score,
            "snippet": chunk.content[:140] + ("..." if len(chunk.content) > 140 else ""),
        }
        for chunk, score in hits
    ]

    reference_blocks = [
        f"[来源: {chunk.doc_name}#{chunk.chunk_id}]\n{chunk.content}"
        for chunk, _ in hits
    ]
    system_prompt = build_interview_prompt(req, reference_blocks)

    llm_messages = [{"role": "system", "content": system_prompt}]
    if not req.messages:
        llm_messages.append(
            {"role": "user", "content": "面试官你好，请结合我的简历、JD 和参考面经开始第一题。"}
        )
    else:
        llm_messages.extend({"role": m.role, "content": m.content} for m in req.messages)

    async def event_generator():
        try:
            if sources_payload:
                yield f"data: {json.dumps({'sources': sources_payload}, ensure_ascii=False)}\n\n"

            stream = await client.chat.completions.create(
                model=MODEL,
                temperature=0.5,
                stream=True,
                messages=llm_messages,
            )
            async for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    yield f"data: {json.dumps({'content': delta}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'error': str(exc)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )


# ============== M4: Agent 工具调用 + 记忆模拟面试接口 ==============
@app.post("/api/interview/agent")
async def interview_agent(req: InterviewRequest):
    try:
        result = await run_interview_agent(
            client=client,
            model=MODEL,
            kb=kb,
            memory=memory,
            jd=req.jd,
            resume=req.resume,
            messages=[{"role": m.role, "content": m.content} for m in req.messages],
        )
        return result
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Agent 运行失败: {exc}") from exc


# ============== Agent + SSE 实时流式模拟面试接口 ==============
@app.post("/api/interview/agent/stream")
async def interview_agent_stream(req: InterviewRequest):
    async def event_generator():
        events = stream_interview_agent(
            client=client,
            model=MODEL,
            kb=kb,
            memory=memory,
            jd=req.jd,
            resume=req.resume,
            messages=[{"role": m.role, "content": m.content} for m in req.messages],
        )
        try:
            async for event in events:
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'error': str(exc)}, ensure_ascii=False)}\n\n"
        finally:
            await events.aclose()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
