import asyncio
import json
import os
from collections.abc import AsyncGenerator
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from openai import AsyncOpenAI

import db
from llm_router import build_chat_kwargs, select_route
from rag import SimpleKnowledgeBase

load_dotenv()

MEMORY_FILE = Path(__file__).parent / "memory_store.json"


# ============== 1. 长期记忆：评分档案落盘（重启不丢） ==============
class MemoryStore:
    def __init__(self, path: Path | None = None) -> None:
        # 未指定路径且配置了数据库：使用 Supabase
        # 指定路径（如 eval.py 的临时文件）或未配置数据库：使用本地 JSON
        self.use_db = path is None and db.is_db_configured()
        self.path = path if path is not None else MEMORY_FILE
        self.records: list[dict[str, Any]] = self._load()

    def _load(self) -> list[dict[str, Any]]:
        if self.use_db:
            return db.fetch_scores()
        if not self.path.exists():
            return []
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save(self) -> None:
        self.path.write_text(
            json.dumps(self.records, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def record_score(self, topic: str, score: int, comment: str) -> dict[str, Any]:
        entry = {
            "topic": topic,
            "score": max(0, min(100, int(score))),
            "comment": comment,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        if self.use_db:
            db.insert_score(entry["topic"], entry["score"], entry["comment"], entry["time"])
            self.records.append(entry)
            return entry
        self.records.append(entry)
        self._save()
        return entry

    def get_records(self) -> list[dict[str, Any]]:
        if self.use_db:
            self.records = db.fetch_scores()
        return list(self.records)

    def clear(self) -> None:
        if self.use_db:
            db.clear_scores()
            self.records = []
            return
        self.records = []
        self._save()


# ============== 2. 工具说明书（发给大模型看的“菜单”） ==============
TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_interview_bank",
            "description": "检索面经知识库，获取相关高频考点、参考答案或架构资料。需要出题或核对专业知识点时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "检索关键词或问题，例如 'SSE 断线重连' 或 'RAG 混合检索'",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_score",
            "description": "当候选人回答了一道面试题后，记录该题的得分（0-100）和简短点评到长期档案中。",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "考察的知识点名称，如 'SSE 流式解码'"},
                    "score": {"type": "integer", "description": "本题得分，0 到 100 的整数"},
                    "comment": {"type": "string", "description": "一句话点评亮点或短板"},
                },
                "required": ["topic", "score", "comment"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_score_summary",
            "description": "查看候选人历史面试得分和薄弱项，方便决定下一步是否针对薄弱点追问。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


# ============== 3. 短期记忆：滑动窗口 + 摘要压缩 ==============
async def compress_messages(
    client: AsyncOpenAI,
    model: str | None,
    messages: list[dict[str, str]],
    window_size: int = 6,
) -> tuple[list[dict[str, str]], str]:
    """对话超过 window_size 条时，把更早的记录压缩成摘要，只保留最近 window_size 条原文"""
    if len(messages) <= window_size:
        return messages, ""

    older = messages[:-window_size]
    recent = messages[-window_size:]
    # 保留原有 model 参数以兼容旧调用；摘要始终使用快速路线
    summary_route = select_route("summary")
    history_text = "\n".join(f"{m['role']}: {m['content']}" for m in older)

    resp = await client.chat.completions.create(
        **build_chat_kwargs(summary_route),
        temperature=0.2,
        messages=[
            {
                "role": "system",
                "content": "请用 3 句话以内总结下面这段早期模拟面试的核心内容：问了什么题、候选人答得如何、暴露了什么短板。",
            },
            {"role": "user", "content": history_text},
        ],
    )
    summary = (resp.choices[0].message.content or "").strip()
    compressed = [{"role": "system", "content": f"【早期面试对话摘要】\n{summary}"}] + recent
    return compressed, summary


# ============== 4. Agent 核心循环（思考 -> 调工具 -> 拿结果 -> 回复） ==============
def _build_working_messages(
    compressed_msgs: list[dict[str, str]],
    jd: str,
    resume: str,
) -> list[dict[str, Any]]:
    """构建普通 Agent 和流式 Agent 共用的初始上下文。"""
    system_prompt = (
        "你是一位专业、犀利但友好的 AI 应用开发技术面试官 Agent。\n"
        "你拥有 3 个工具可以按需自主调用：\n"
        "1. 当候选人刚回答完你的问题时，先调用 `record_score` 给这道题打分并记录点评；\n"
        "2. 当你需要结合面经知识库出题、追问或核对知识点时，调用 `search_interview_bank`；\n"
        "3. 当你想回顾候选人历史薄弱项时，调用 `get_score_summary`。\n"
        "拿到工具结果后，用简洁口语化的 2-3 句话点评，再抛出 1 个有深度的下一题。\n\n"
        f"【目标 JD】\n{jd}\n\n"
        f"【候选人简历】\n{resume}"
    )

    working_messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    if not compressed_msgs:
        working_messages.append(
            {"role": "user", "content": "面试官你好，请先查一下面经知识库，结合我的简历出第一道题。"}
        )
    else:
        working_messages.extend(compressed_msgs)
    return working_messages


def _execute_tool_call(
    name: str,
    arguments: str,
    kb: SimpleKnowledgeBase,
    memory: MemoryStore,
) -> tuple[dict[str, Any], str, list[dict[str, Any]]]:
    """执行模型请求的工具，返回调用轨迹、工具结果和新增检索来源。"""
    new_sources: list[dict[str, Any]] = []

    try:
        args = json.loads(arguments or "{}")
    except json.JSONDecodeError:
        args = {}

    if name == "search_interview_bank":
        query = str(args.get("query", "")).strip()
        hits = kb.search(query, top_k=2) if query else []
        for chunk, score in hits:
            new_sources.append(
                {
                    "source": f"{chunk.doc_name}#{chunk.chunk_id}",
                    "score": score,
                    "snippet": chunk.content[:140]
                    + ("..." if len(chunk.content) > 140 else ""),
                }
            )
        result_obj = [
            {
                "source": f"{chunk.doc_name}#{chunk.chunk_id}",
                "score": score,
                "content": chunk.content,
            }
            for chunk, score in hits
        ]
        result_str = json.dumps(result_obj, ensure_ascii=False)
        preview = f"命中 {len(hits)} 条面经"

    elif name == "record_score":
        entry = memory.record_score(
            topic=str(args.get("topic", "综合问题")),
            score=int(args.get("score", 70)),
            comment=str(args.get("comment", "")),
        )
        result_str = json.dumps({"saved": entry}, ensure_ascii=False)
        preview = f"已记录 {entry['topic']}: {entry['score']}分"

    elif name == "get_score_summary":
        records = memory.get_records()
        result_str = json.dumps(records, ensure_ascii=False)
        preview = f"读取到 {len(records)} 条历史评分"

    else:
        result_str = json.dumps({"error": f"未知工具: {name}"}, ensure_ascii=False)
        preview = "未知工具"

    trace = {"tool": name, "args": args, "result": preview}
    return trace, result_str, new_sources


async def run_interview_agent(
    client: AsyncOpenAI,
    kb: SimpleKnowledgeBase,
    memory: MemoryStore,
    jd: str,
    resume: str,
    messages: list[dict[str, str]],
    max_steps: int = 4,
    # 放在末尾，避免影响前面的必填参数；调用方传入 model 时仍然有效
    *,
    model: str | None = None,
) -> dict[str, Any]:
    # 显式传入 model 时优先使用它；否则使用默认面试路由
    interview_route = select_route("interview")
    if model is not None:
        interview_route.model = model
    compressed_msgs, summary = await compress_messages(client, model, messages)

    working_messages = _build_working_messages(compressed_msgs, jd, resume)

    tool_traces: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []

    for _ in range(max_steps):
        resp = await client.chat.completions.create(
            **build_chat_kwargs(interview_route),
            temperature=0.4,
            messages=working_messages,
            tools=TOOLS_SCHEMA,
            tool_choice="auto",
        )
        msg = resp.choices[0].message

        # 如果模型没有要求调用工具，说明已经生成最终回复，直接结束循环
        if not msg.tool_calls:
            return {
                "reply": msg.content or "",
                "tool_traces": tool_traces,
                "sources": sources,
                "scores": memory.get_records(),
                "memory_summary": summary,
            }

        # 把模型发起的 tool_calls 原样记入上下文
        working_messages.append(
            {
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in msg.tool_calls
                ],
            }
        )

        # 逐个执行模型要求的本地 Python 工具
        for tc in msg.tool_calls:
            trace, result_str, new_sources = _execute_tool_call(
                name=tc.function.name,
                arguments=tc.function.arguments,
                kb=kb,
                memory=memory,
            )
            tool_traces.append(trace)
            sources.extend(new_sources)
            working_messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": result_str,
                }
            )

    # 兜底：超过最大步数还没结束，防止无限循环烧 Token
    return {
        "reply": "本轮工具调用步数已达上限，请继续你的回答。",
        "tool_traces": tool_traces,
        "sources": sources,
        "scores": memory.get_records(),
        "memory_summary": summary,
    }


async def stream_interview_agent(
    client: AsyncOpenAI,
    kb: SimpleKnowledgeBase,
    memory: MemoryStore,
    jd: str,
    resume: str,
    messages: list[dict[str, str]],
    max_steps: int = 4,
    # 放在末尾，避免影响前面的必填参数；调用方传入 model 时仍然有效
    *,
    model: str | None = None,
) -> AsyncGenerator[dict[str, Any], None]:
    """实时推送 Agent 的记忆摘要、工具轨迹、检索来源、评分和回复文本。"""
    # 显式传入 model 时优先使用它；否则使用默认面试路由
    interview_route = select_route("interview")
    if model is not None:
        interview_route.model = model
    compressed_msgs, summary = await compress_messages(client, model, messages)
    if summary:
        yield {"memory_summary": summary}

    working_messages = _build_working_messages(compressed_msgs, jd, resume)
    has_previous_content = False

    for _ in range(max_steps):
        stream = await client.chat.completions.create(
            **build_chat_kwargs(interview_route),
            temperature=0.4,
            messages=working_messages,
            stream=True,
            tools=TOOLS_SCHEMA,
            tool_choice="auto",
        )

        content_parts: list[str] = []
        # 流式返回的工具调用会拆成多个片段，按 index 拼接为完整调用
        pending_calls: dict[int, dict[str, Any]] = {}
        needs_separator = has_previous_content

        try:
            async for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta

                if delta.content:
                    if needs_separator:
                        yield {"content": "\n\n"}
                        needs_separator = False
                    content_parts.append(delta.content)
                    has_previous_content = True
                    yield {"content": delta.content}

                for tc in delta.tool_calls or []:
                    call = pending_calls.setdefault(
                        tc.index,
                        {
                            "id": "",
                            "type": "function",
                            "function": {"name": "", "arguments": ""},
                        },
                    )
                    if tc.id:
                        call["id"] += tc.id
                    if tc.function:
                        if tc.function.name:
                            call["function"]["name"] += tc.function.name
                        if tc.function.arguments:
                            call["function"]["arguments"] += tc.function.arguments
        finally:
            await stream.close()

        if not pending_calls:
            yield {"scores": memory.get_records()}
            return

        tool_calls = [pending_calls[index] for index in sorted(pending_calls)]
        working_messages.append(
            {
                "role": "assistant",
                "content": "".join(content_parts),
                "tool_calls": tool_calls,
            }
        )

        for tc in tool_calls:
            name = tc["function"]["name"]
            trace, result_str, new_sources = _execute_tool_call(
                name=name,
                arguments=tc["function"]["arguments"],
                kb=kb,
                memory=memory,
            )
            working_messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": result_str,
                }
            )
            yield {"tool_trace": trace}
            if new_sources:
                yield {"sources": new_sources}
            if name == "record_score":
                yield {"scores": memory.get_records()}

    yield {"content": "本轮工具调用步数已达上限，请继续你的回答。"}


# ============== 单独运行测试 ==============
async def _demo() -> None:
    client = AsyncOpenAI(
        api_key=os.getenv("LLM_API_KEY"),
        base_url=os.getenv("LLM_BASE_URL"),
    )
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")

    kb = SimpleKnowledgeBase(use_db=False)
    kb.add_document(
        "demo-bank.md",
        "【SSE 流式输出】前端用 fetch + ReadableStream + TextDecoder({ stream: true }) 防中文乱码，"
        "用 buffer 按 \\n\\n 切完整帧。\n"
        "【RAG 混合检索】线上把 BM25 关键词检索和向量检索结合，再做 Rerank 精排。",
    )
    memory = MemoryStore(path=MEMORY_FILE)

    demo_messages = [
        {"role": "assistant", "content": "请讲讲大模型流式对话为什么用 SSE 而不用 WebSocket？"},
        {
            "role": "user",
            "content": "因为 AI 对话本质是服务端单向推送，SSE 基于普通 HTTP，开发维护成本低，也更容易穿透公司网关和代理。",
        },
    ]

    result = await run_interview_agent(
        client=client,
        model=model,
        kb=kb,
        memory=memory,
        jd="AI 应用研发工程师，熟悉 SSE、RAG、Agent",
        resume="5 年前端，熟悉 React/TS，正在做 OfferPilot",
        messages=demo_messages,
    )

    print("=== Agent 自动调用的工具轨迹 ===")
    for t in result["tool_traces"]:
        print(f"  -> {t['tool']}({t['args']}) => {t['result']}")
    print("\n=== 面试官最终回复 ===")
    print(result["reply"])
    print("\n=== 已落盘的长期记忆（memory_store.json） ===")
    print(json.dumps(result["scores"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(_demo())