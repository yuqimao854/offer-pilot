"""OfferPilot 默认知识库与提示词。"""

import json

from schemas import AnalyzeRequest, InterviewRequest, MatchReport


DEFAULT_INTERVIEW_BANK = """
【SSE 流式输出高频面经】大模型流式输出通常使用 Server-Sent Events (SSE) 而不是 WebSocket，因为对话生成是服务端单向推送，基于 HTTP 更易穿透代理与网关。前端使用 fetch 配合 ReadableStream 和 TextDecoder({ stream: true }) 处理 UTF-8 中文多字节分包，并用 buffer 按 \\n\\n 切分完整帧。

【RAG 检索增强高频面经】RAG 的核心流程包括文档切块 (Chunking)、向量化/建索引、检索 (Retrieval) 和增强生成。生产环境为了提升召回率，通常采用向量检索 + BM25 关键词检索的混合检索 (Hybrid Search)，再配合 Rerank 精排。

【Agent 编排与记忆高频面经】LLM 本身无状态，多轮对话超过上下文窗口需要做滑动窗口 + 摘要压缩（短期记忆），跨会话用户画像则存入数据库或向量库（长期记忆）。

【防幻觉工程方案面经】降低大模型幻觉的常见四层防线：Prompt 约束占位符与低 temperature、Schema 强制输出 source_quote 原文依据、后端正则/代码校验关键数字、前端高亮原文交由人工确认。
""".strip()


def build_analyze_prompt(req: AnalyzeRequest) -> tuple[str, str]:
    schema_hint = json.dumps(MatchReport.model_json_schema(), ensure_ascii=False)
    system_prompt = (
        "你是一位资深 AI 应用研发面试官与简历顾问。请对比候选人简历与目标 JD，给出客观、可落地的诊断报告。\n"
        "严格遵守防幻觉规则：\n"
        "1. 禁止编造简历中没有的项目经历或量化数字；如果建议补充数据，必须用 [待补充] 占位。\n"
        "2. 每条 rewrite_suggestions 必须包含 source_quote，且必须逐字摘抄自候选人简历原文。\n"
        f"3. 必须只输出合法 JSON，严格符合以下 JSON Schema：\n{schema_hint}"
    )
    user_prompt = f"【目标 JD】\n{req.jd}\n\n【候选人简历】\n{req.resume}"
    return system_prompt, user_prompt


def build_interview_prompt(req: InterviewRequest, reference_blocks: list[str]) -> str:
    rag_context = ""
    if reference_blocks:
        rag_context = (
            "\n\n【参考面经知识库（优先结合以下资料出题、追问或点评，引用时标明来源编号）】\n"
            + "\n\n".join(reference_blocks)
        )
    system_prompt = (
        "你是一位专业、犀利但友好的 AI 应用开发技术面试官，正在进行 1 对 1 模拟面试。\n"
        "规则：\n"
        "1. 每次只问 1 个核心问题，结合候选人的简历、目标 JD 和参考面经深入追问。\n"
        "2. 如果候选人刚回答了上一题，先用 2-3 句话点评亮点和不足，再抛出下一道追问。\n"
        "3. 回答简洁、口语化、有技术深度，不要一次抛出长篇大论。\n\n"
        f"【目标 JD】\n{req.jd}\n\n"
        f"【候选人简历】\n{req.resume}"
        f"{rag_context}"
    )
    return system_prompt
