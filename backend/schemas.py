"""OfferPilot API 请求与响应数据结构。"""

from typing import Literal

from pydantic import BaseModel, Field


class AnalyzeRequest(BaseModel):
    jd: str = Field(..., min_length=10, description="岗位描述 JD")
    resume: str = Field(..., min_length=10, description="候选人简历")


class RewriteSuggestion(BaseModel):
    source_quote: str = Field(..., description="简历原文中的对应句子，必须逐字引用")
    original: str = Field(..., description="原简历中待优化的表达")
    improved: str = Field(..., description="优化后的表达，禁止编造数据，缺数据用[待补充]")
    reason: str = Field(..., description="为什么这样改更能打动面试官")


class MatchReport(BaseModel):
    score: int = Field(..., ge=0, le=100, description="简历与 JD 的综合匹配分 0-100")
    summary: str = Field(..., description="一句话总体评价")
    strengths: list[str] = Field(..., description="匹配亮点")
    gaps: list[str] = Field(..., description="核心短板或缺失技能")
    rewrite_suggestions: list[RewriteSuggestion] = Field(..., description="逐条简历改写建议")


class InterviewMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class InterviewRequest(BaseModel):
    jd: str
    resume: str
    messages: list[InterviewMessage] = Field(default_factory=list)
    use_rag: bool = True


class KBDocumentRequest(BaseModel):
    doc_name: str = Field(..., min_length=1, description="文档名称")
    content: str = Field(..., min_length=10, description="文档正文内容")
