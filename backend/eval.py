import asyncio
import json
import re
import time
from pathlib import Path

from fastapi import Response

from agent import MemoryStore, run_interview_agent
from llm_router import select_route
from main import AnalyzeRequest, analyze_resume, client, kb


# ============== 1. RAG 召回率评测 (Recall@2) ==============
def eval_rag() -> dict:
    test_cases = [
        {"query": "前端怎么防止 SSE 中文乱码和分包？", "expected_keyword": "TextDecoder"},
        {"query": "生产环境怎么提升 RAG 召回率？", "expected_keyword": "Hybrid Search"},
        {"query": "多轮对话超过上下文窗口怎么处理记忆？", "expected_keyword": "滑动窗口"},
        {"query": "怎么降低大模型幻觉、保证有原文依据？", "expected_keyword": "source_quote"},
        # 同义表达测试：用户换一种说法提问，检验向量检索能否找到含义相近的片段
        {"query": "怎么实现打字机效果且不出现奇怪符号？", "expected_keyword": "TextDecoder"},
    ]

    passed = 0
    latencies_ms = []
    details = []

    for case in test_cases:
        t0 = time.perf_counter()
        hits = kb.search(case["query"], top_k=2)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        latencies_ms.append(elapsed_ms)

        combined = "\n".join(chunk.content for chunk, _ in hits)
        hit_ok = case["expected_keyword"] in combined
        if hit_ok:
            passed += 1

        details.append(
            {
                "query": case["query"],
                "passed": hit_ok,
                "latency_ms": elapsed_ms,
                "top_sources": [f"{c.doc_name}#{c.chunk_id}" for c, _ in hits],
            }
        )

    return {
        "metric": "RAG Recall@2",
        "passed": passed,
        "total": len(test_cases),
        "rate": f"{round(passed / len(test_cases) * 100, 1)}%",
        "avg_latency_ms": round(sum(latencies_ms) / len(latencies_ms), 2),
        "details": details,
    }


# ============== 2. M1 结构化输出 + 防幻觉评测 ==============
async def eval_analyze_anti_hallucination() -> dict:
    jd = "岗位：AI 应用前端工程师，熟悉 React、TypeScript、SSE 流式交互与 RAG 落地。"
    # 故意不给任何百分比数据，测试模型会不会凭空编造数字
    resume = "3年前端开发工程师，熟悉 React 和 TypeScript，负责过公司中后台系统的日常迭代和页面维护。"

    route = select_route("analyze")
    response = Response()
    t0 = time.perf_counter()
    # eval 直接调用接口函数，传入 Response 接收路由诊断信息
    report = await analyze_resume(AnalyzeRequest(jd=jd, resume=resume), response=response)
    elapsed_s = round(time.perf_counter() - t0, 2)

    fabricated_numbers = []
    quote_ok = True
    for item in report.rewrite_suggestions:
        # 检查有没有编造原简历里不存在的百分比数字
        for pct in re.findall(r"\d+%", item.improved):
            if pct not in resume:
                fabricated_numbers.append(pct)
        if not item.source_quote.strip():
            quote_ok = False

    no_hallucination = len(fabricated_numbers) == 0
    return {
        "metric": "M1 Schema & Anti-Hallucination",
        "schema_valid": True,
        "source_quote_present": quote_ok,
        "no_fabricated_percentage": no_hallucination,
        "fabricated_found": fabricated_numbers,
        "model": response.headers.get("X-OfferPilot-Model", route.model),
        "thinking_enabled": route.thinking_enabled,
        "latency_s": elapsed_s,
    }


# ============== 3. M4 Agent 工具调用准确率评测 ==============
async def eval_agent_tool_calling() -> dict:
    tmp_mem_path = Path(__file__).parent / "_eval_tmp_memory.json"
    tmp_memory = MemoryStore(path=tmp_mem_path)

    demo_messages = [
        {"role": "assistant", "content": "请简述为什么线上 RAG 常采用混合检索？"},
        {
            "role": "user",
            "content": "因为只用关键词检索遇到同义词就搜不到，所以把关键词检索和向量检索合并，再做 Rerank 精排。",
        },
    ]

    t0 = time.perf_counter()
    try:
        res = await run_interview_agent(
            client=client,
            kb=kb,
            memory=tmp_memory,
            jd="AI 应用研发工程师",
            resume="5年前端开发，熟悉 React/TS/RAG",
            messages=demo_messages,
        )
    finally:
        if tmp_mem_path.exists():
            tmp_mem_path.unlink()

    elapsed_s = round(time.perf_counter() - t0, 2)
    called_tools = [t["tool"] for t in res["tool_traces"]]
    called_record_score = "record_score" in called_tools

    return {
        "metric": "M4 Agent Tool Calling",
        "called_record_score": called_record_score,
        "called_tools": called_tools,
        "latency_s": elapsed_s,
    }


async def main() -> None:
    print("开始运行 OfferPilot 自动化评测 (Eval)...\n")

    rag_res = eval_rag()
    print(f"[1/3] {rag_res['metric']}: {rag_res['passed']}/{rag_res['total']} ({rag_res['rate']}), 平均耗时 {rag_res['avg_latency_ms']} ms")

    m1_res = await eval_analyze_anti_hallucination()
    print(
        f"[2/3] {m1_res['metric']}: Schema通过={m1_res['schema_valid']}, "
        f"无编造百分比={m1_res['no_fabricated_percentage']}, "
        f"模型={m1_res['model']}, "
        f"深度思考={'关闭 (enable_thinking=false)' if m1_res['thinking_enabled'] is False else '模型默认'}, "
        f"耗时 {m1_res['latency_s']} s"
    )

    m4_res = await eval_agent_tool_calling()
    print(
        f"[3/3] {m4_res['metric']}: 触发record_score={m4_res['called_record_score']}, "
        f"调用轨迹={m4_res['called_tools']}, 耗时 {m4_res['latency_s']} s"
    )

    report = {
        "rag": rag_res,
        "m1_analyze": m1_res,
        "m4_agent": m4_res,
    }
    out_path = Path(__file__).parent / "eval_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n完整评测报告已保存到: {out_path}")


if __name__ == "__main__":
    asyncio.run(main())