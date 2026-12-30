"""OfferPilot FastAPI 入口：初始化应用并注册所有 API 路由。"""

import json
import logging
import os
import threading
import time
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from openai import AsyncOpenAI
from starlette.concurrency import run_in_threadpool
from pydantic import ValidationError

from db import is_db_configured
from agent import MemoryStore, run_interview_agent, stream_interview_agent
from llm_router import build_chat_kwargs, get_routing_summary, select_route
from prompts import DEFAULT_INTERVIEW_BANK, build_analyze_prompt, build_interview_prompt
from rag import SimpleKnowledgeBase, is_local_embedding_disabled
from storage import CONTENT_TYPES, delete_from_oss, upload_file_to_storage, extract_text_from_file, is_storage_configured, upload_to_oss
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
    # 允许跨域前端读取本次分析使用的模型和耗时
    expose_headers=["X-OfferPilot-Model", "X-OfferPilot-Latency-Ms"],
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
        "oss": "supabase-storage" if is_storage_configured() else "disabled",
        "model_routing": get_routing_summary(),
        "embedding": "disabled" if is_local_embedding_disabled() else "fastembed",
    }


# ============== M3: 知识库接口 ==============
logger = logging.getLogger(__name__)
# 让直接运行 uvicorn 时也能看到模型路由日志
if not logging.getLogger().handlers and not logger.handlers:
    log_handler = logging.StreamHandler()
    log_handler.setFormatter(logging.Formatter("%(levelname)s: %(name)s - %(message)s"))
    logger.addHandler(log_handler)
    logger.setLevel(logging.INFO)
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
# 串行写入知识库，避免同时上传时生成重复的片段编号
kb_write_lock = threading.Lock()


@app.get("/api/kb/docs")
async def list_kb_docs():
    # 每个上传到 OSS 的文件都有唯一地址，因此同名文件也会分别显示
    # 没有原文件的旧文档和手动粘贴内容，仍按文档名合并
    grouped: dict[tuple[str, str], dict] = {}
    for chunk in kb.chunks:
        key = ("file", chunk.file_url) if chunk.file_url else ("text", chunk.doc_name)
        if key not in grouped:
            grouped[key] = {
                "doc_name": chunk.doc_name,
                "chunks": 0,
                "file_url": chunk.file_url,
            }
        grouped[key]["chunks"] += 1
    return {"total_chunks": len(kb.chunks), "docs": list(grouped.values())}


@app.post("/api/kb/docs")
async def add_kb_doc(req: KBDocumentRequest):
    doc_name = req.doc_name.strip()
    content = req.content.strip()

    def save() -> tuple[int, str | None]:
        file_url = None
        # 手动粘贴的文字也保存为云端文件，方便之后查看完整内容
        if content and is_storage_configured():
            filename = doc_name if Path(doc_name).suffix.lower() in (".txt", ".md") else doc_name + ".txt"
            try:
                file_url = upload_file_to_storage(
                    filename,
                    req.content.encode("utf-8"),
                    content_type="text/plain; charset=utf-8",
                )
            except RuntimeError as error:
                raise HTTPException(status_code=502, detail=str(error)) from None

        try:
            with kb_write_lock:
                chunks_added = kb.add_document(doc_name, content, file_url=file_url)
        except Exception as error:
            logger.warning("文字切块入库失败（%s）", type(error).__name__)
            if file_url:
                try:
                    delete_from_oss(file_url)
                except RuntimeError:
                    logger.warning("清理保存失败的 OSS 文件时出错")
                raise HTTPException(
                    status_code=500, detail="文字切块入库失败，请检查后端和数据库后重试"
                ) from None
            raise
        return chunks_added, file_url

    chunks_added, file_url = await run_in_threadpool(save)
    return {
        "doc_name": doc_name,
        "chunks_added": chunks_added,
        "total_chunks": len(kb.chunks),
        "file_url": file_url,
    }


@app.post("/api/kb/upload")
def upload_kb_file(
    file: UploadFile = File(...),
    doc_name: str | None = Form(default=None),
):
    """保存原始文件到 OSS，再提取正文、切块并写入知识库。"""
    # FastAPI 会把同步接口放到线程池中执行，避免上传和向量化阻塞其他请求
    requested_name = (doc_name or "").strip()
    doc_name = (file.filename or "").replace("\\", "/").split("/")[-1].strip()
    ext = Path(doc_name).suffix.lower()
    if ext not in CONTENT_TYPES:
        raise HTTPException(status_code=400, detail="仅支持 .pdf、.md、.txt 文件")

    content_bytes = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件不能超过 10 MB")

    # 先验证正文，无法提取文字的文件不会留下无用的云端文件
    try:
        text = extract_text_from_file(doc_name, content_bytes)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    if len(text) < 10:
        raise HTTPException(
            status_code=400,
            detail="文件中可提取的文字少于 10 个字。扫描版 PDF 可能只有图片，请上传可复制文字的文件或直接粘贴内容。",
        )

    # 文件类型始终以原始文件的扩展名为准；自定义名称只用于知识库展示
    custom_name = requested_name or doc_name

    file_url = None
    if is_storage_configured():
        try:
            file_url = upload_to_oss(doc_name, content_bytes, CONTENT_TYPES[ext])
        except RuntimeError as error:
            raise HTTPException(status_code=502, detail=str(error)) from None

    try:
        with kb_write_lock:
            chunks_added = kb.add_document(custom_name, text, file_url=file_url)
            total_chunks = len(kb.chunks)
    except Exception as error:
        logger.warning("文件切块入库失败（%s）", type(error).__name__)
        if file_url:
            try:
                delete_from_oss(file_url)
            except RuntimeError:
                logger.warning("清理上传失败的 OSS 文件时出错")
        raise HTTPException(status_code=500, detail="文件切块入库失败，请检查后端和数据库后重试") from None

    return {
        "doc_name": custom_name,
        "chunks_added": chunks_added,
        "total_chunks": total_chunks,
        "file_url": file_url,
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
async def analyze_resume(req: AnalyzeRequest, response: Response = None):  # type: ignore[assignment]
    system_prompt, user_prompt = build_analyze_prompt(req)
    route = select_route("analyze")
    started = time.perf_counter()

    last_error = ""
    for _ in range(3):
        try:
            resp = await client.chat.completions.create(
                **build_chat_kwargs(route),
                temperature=0.2,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            raw = resp.choices[0].message.content or "{}"
            report = MatchReport.model_validate_json(raw)
            # 耗时包含模型调用和可能发生的重试；诊断信息放在响应头，不改变 JSON
            latency_ms = round((time.perf_counter() - started) * 1000)
            if response is not None:
                response.headers["X-OfferPilot-Model"] = route.model
                response.headers["X-OfferPilot-Latency-Ms"] = str(latency_ms)
            logger.info(
                "简历分析完成: route=%s, model=%s, thinking=%s, latency_ms=%d",
                route.tier,
                route.model,
                "default" if route.thinking_enabled is None else route.thinking_enabled,
                latency_ms,
            )
            return report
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

            route = select_route("interview")
            stream = await client.chat.completions.create(
                **build_chat_kwargs(route),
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
            # model=None 表示由 Agent 自动为面试和摘要选择对应路线
            model=None,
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
            # model=None 表示由 Agent 自动为面试和摘要选择对应路线
            model=None,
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
