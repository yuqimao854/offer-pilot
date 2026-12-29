import math
import re
from collections import Counter
from dataclasses import dataclass


@dataclass
class DocChunk:
    doc_name: str
    chunk_id: int
    content: str


def split_text(text: str, chunk_size: int = 300, overlap: int = 50) -> list[str]:
    """把长文档切成带重叠的短块（防止一句话被从中间劈断）"""
    text = text.strip()
    if not text:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = end - overlap  # 往回退 overlap 个字符，保留上下文衔接
    return chunks


def tokenize(text: str) -> list[str]:
    """中英文混合分词：英文按词切，中文按单字 + 双字切"""
    text = text.lower()
    en_tokens = re.findall(r"[a-z0-9_+#.-]+", text)
    zh_chars = re.findall(r"[\u4e00-\u9fff]", text)
    zh_bigrams = [zh_chars[i] + zh_chars[i + 1] for i in range(len(zh_chars) - 1)]
    return en_tokens + zh_chars + zh_bigrams


class SimpleKnowledgeBase:
    """轻量级 RAG 知识库（TF-IDF 关键词打分，后续可叠加向量检索做 Hybrid Search）"""

    def __init__(self) -> None:
        self.chunks: list[DocChunk] = []
        self._chunk_tokens: list[Counter[str]] = []

    def add_document(self, doc_name: str, text: str) -> int:
        pieces = split_text(text)
        start_id = len(self.chunks)
        for i, piece in enumerate(pieces):
            self.chunks.append(DocChunk(doc_name=doc_name, chunk_id=start_id + i, content=piece))
            self._chunk_tokens.append(Counter(tokenize(piece)))
        return len(pieces)

    def search(self, query: str, top_k: int = 3) -> list[tuple[DocChunk, float]]:
        if not self.chunks:
            return []
        q_tokens = tokenize(query)
        if not q_tokens:
            return []

        n_docs = len(self.chunks)
        scores: list[tuple[DocChunk, float]] = []

        for chunk, token_counts in zip(self.chunks, self._chunk_tokens):
            doc_len = sum(token_counts.values()) or 1
            score = 0.0
            for t in set(q_tokens):
                tf = token_counts.get(t, 0) / doc_len
                if tf == 0:
                    continue
                df = sum(1 for c in self._chunk_tokens if t in c)
                idf = math.log((n_docs + 1) / (df + 1)) + 1.0
                score += tf * idf
            if score > 0:
                scores.append((chunk, round(score, 4)))

        scores.sort(key=lambda x: x[1], reverse=True)
        return scores[:top_k]


if __name__ == "__main__":
    kb = SimpleKnowledgeBase()
    sample_doc = (
        "【SSE 流式输出高频面经】大模型流式输出通常使用 Server-Sent Events（SSE）而不是 WebSocket，"
        "因为对话生成是服务端单向推送，基于 HTTP 更易穿透代理与网关。前端使用 fetch 配合 ReadableStream "
        "和 TextDecoder({ stream: true }) 处理 UTF-8 中文多字节分包，并用 buffer 按 \\n\\n 切分完整帧。\n\n"
        "【RAG 检索增强高频面经】RAG 的核心流程包括文档切块（Chunking）、向量化/建索引、检索（Retrieval）和增强生成。"
        "生产环境为了提升召回率，通常采用向量检索 + BM25 关键词检索的混合检索（Hybrid Search），再配合 Rerank 精排。\n\n"
        "【Agent 编排与记忆高频面经】LLM 本身无状态，多轮对话超过上下文窗口需要做滑动窗口 + 摘要压缩（短期记忆），"
        "跨会话用户画像则存入数据库或向量库（长期记忆）。"
    )
    count = kb.add_document("ai-interview-bank.md", sample_doc)
    print(f"已入库 {count} 个片段\n")

    for chunk, score in kb.search("前端怎么处理中文乱码和流式分包？", top_k=2):
        print(f"[相关度 {score}] 来源: {chunk.doc_name}#{chunk.chunk_id}")
        print(chunk.content, "\n")