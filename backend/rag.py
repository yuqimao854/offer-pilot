import importlib.util
import logging
import math
import os
import re
import threading
import time
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import db

if TYPE_CHECKING:
    from fastembed import TextEmbedding

logger = logging.getLogger(__name__)

# 中文轻量向量模型：首次使用时下载（约 90MB），之后在本机运行，不消耗大模型 API 额度
EMBEDDING_MODEL = "BAAI/bge-small-zh-v1.5"
# RRF 公式里的固定常数，常用值为 60：让第一名和第二名之间的差距不会过大
RRF_K = 60
SearchMode = Literal["hybrid", "keyword", "vector"]

# 整个进程只加载一份模型，多个知识库共用（相当于前端的模块级单例）
_embedding_model: "TextEmbedding | None" = None
_embedding_unavailable = False
_embedding_lock = threading.RLock()


@dataclass
class DocChunk:
    doc_name: str
    chunk_id: int
    content: str
    # 原文件在对象存储中的地址；手动粘贴的文字没有原文件
    file_url: str | None = None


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


def _normalize(vector: Any) -> list[float]:
    """把向量的长度变成 1（归一化），这样两个向量逐项相乘再相加就是余弦相似度"""
    values = [float(x) for x in vector]
    length = math.sqrt(sum(x * x for x in values))
    if length == 0:
        return values
    return [x / length for x in values]


def _disable_embeddings(error: Exception) -> None:
    """向量模型出错时只提醒一次，避免每次搜索都重复等待下载"""
    global _embedding_model, _embedding_unavailable
    _embedding_model = None
    _embedding_unavailable = True
    logger.warning(
        "向量模型 %s 不可用，已自动降级为仅关键词检索（本次运行期间不再重试，"
        "重启后端可重新尝试）。原因：%s: %s",
        EMBEDDING_MODEL, type(error).__name__, error,
    )


def is_local_embedding_disabled() -> bool:
    """低内存云服务器可主动关闭本地向量模型，只使用关键词检索"""
    return os.getenv("DISABLE_LOCAL_EMBEDDING", "").strip().lower() in ("1", "true", "yes")


def _is_fastembed_installed() -> bool:
    """只检查是否安装，不导入或加载向量模型"""
    try:
        return importlib.util.find_spec("fastembed") is not None
    except (ImportError, ValueError):
        return False


# DashScope 的 text-embedding-v4 每次最多处理 10 条文本
EMBEDDING_BATCH_SIZE = 10
_cloud_client: Any = None
_cloud_client_config: tuple[str, str] | None = None


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def _cloud_api_key() -> str:
    """未单独配置向量接口密钥时，复用大模型的密钥"""
    return _env("EMBEDDING_API_KEY") or _env("LLM_API_KEY")


def _use_cloud_embedding() -> bool:
    """优先级 1：配置了云端向量模型且有可用密钥"""
    return bool(_env("EMBEDDING_MODEL") and _cloud_api_key())


def _use_local_keyword_only() -> bool:
    return is_local_embedding_disabled() or not _is_fastembed_installed()


def _use_keyword_only() -> bool:
    """云端和本地向量都不可用时，自动只使用关键词检索"""
    return not _use_cloud_embedding() and _use_local_keyword_only()


def get_embedding_status() -> str:
    if _use_cloud_embedding():
        return f"api:{_env('EMBEDDING_MODEL')}"
    if is_local_embedding_disabled():
        return "disabled"
    if not _is_fastembed_installed() or _embedding_unavailable:
        return "unavailable"
    return "fastembed"


def _get_embedding_model() -> "TextEmbedding | None":
    """懒加载：第一次需要把文字转成向量时才加载模型"""
    global _embedding_model
    with _embedding_lock:
        if _use_local_keyword_only():
            return None
        if _embedding_model is not None:
            return _embedding_model
        if _embedding_unavailable:
            return None
        try:
            # 放在函数内部导入：即使没安装 fastembed，关键词检索也能正常使用
            from fastembed import TextEmbedding

            # fastembed 默认存在系统临时目录，可能被清理；这里改存到用户的缓存目录
            cache_dir = os.getenv("FASTEMBED_CACHE_PATH") or str(
                Path.home() / ".cache" / "offer-pilot" / "fastembed"
            )
            # 已有缓存时优先离线加载；首次运行直接下载，避免打印没有缓存的误导性错误
            cache = Path(cache_dir)
            if cache.is_dir() and any(cache.glob("**/model_optimized.onnx")):
                try:
                    _embedding_model = TextEmbedding(
                        model_name=EMBEDDING_MODEL, cache_dir=cache_dir, local_files_only=True
                    )
                except Exception:
                    _embedding_model = None
            if _embedding_model is None:
                # 从 HuggingFace 下载（可用 HF_ENDPOINT 指定镜像）
                _embedding_model = TextEmbedding(model_name=EMBEDDING_MODEL, cache_dir=cache_dir)
            return _embedding_model
        except Exception as error:
            _disable_embeddings(error)
            return None


def _embed_cloud(texts: list[str]) -> list[list[float]] | None:
    """调用 OpenAI 兼容的云端向量接口；失败时本次降级为关键词检索，下次请求可重试"""
    global _cloud_client, _cloud_client_config
    model = _env("EMBEDDING_MODEL")
    try:
        from openai import OpenAI

        api_key = _cloud_api_key()
        base_url = _env("EMBEDDING_BASE_URL") or _env("LLM_BASE_URL")
        embedding_dims = int(_env("EMBEDDING_DIMENSIONS") or "512")
        if embedding_dims <= 0:
            raise ValueError("EMBEDDING_DIMENSIONS 必须是正整数")

        # 复用同一个客户端，保留已建立的网络连接，减少每次检索的等待时间
        with _embedding_lock:
            config = (api_key, base_url)
            if _cloud_client is None or _cloud_client_config != config:
                _cloud_client = OpenAI(
                    api_key=api_key,
                    base_url=base_url or "https://api.openai.com/v1",
                    timeout=20.0,
                    max_retries=1,
                )
                _cloud_client_config = config
            client = _cloud_client

        vectors: list[list[float]] = []
        for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
            batch = texts[start:start + EMBEDDING_BATCH_SIZE]
            response = client.embeddings.create(
                model=model, input=batch, dimensions=embedding_dims, encoding_format="float"
            )
            # 按接口返回的 index 排序，保证向量与输入文本一一对应
            data = sorted(response.data, key=lambda item: item.index)
            if [item.index for item in data] != list(range(len(batch))):
                raise ValueError("云端返回的向量与输入文本不一致")
            for item in data:
                values = [float(x) for x in item.embedding]
                if len(values) != embedding_dims or not all(math.isfinite(x) for x in values):
                    raise ValueError("云端返回的向量维度或数值不正确")
                vectors.append(_normalize(values))
        return vectors
    except Exception as error:
        # 不记录原始错误内容，避免其中包含密钥、服务地址或文档内容
        status = getattr(error, "status_code", None)
        logger.warning(
            "云端向量模型 %s 调用失败（%s%s），本次自动降级为 TF-IDF 关键词检索",
            model, type(error).__name__, f", HTTP {status}" if status else "",
        )
        return None


def _embed(texts: list[str]) -> list[list[float]] | None:
    """批量把文字转成归一化向量；关闭或失败时返回 None，由调用方降级"""
    # 1. 云端 API -> 2. 本地 fastembed -> 3. None（仅关键词检索）
    # 云端失败时不改用本地模型，避免把不同模型生成的向量混在一起比较
    if _use_cloud_embedding():
        return _embed_cloud(texts)
    with _embedding_lock:
        if _use_keyword_only():
            return None
        model = _get_embedding_model()
        if model is None:
            return None
        try:
            vectors = [_normalize(v) for v in model.embed(texts)]
            if len(vectors) != len(texts):
                raise ValueError("生成的向量数量与输入文本数量不一致")
            return vectors
        except Exception as error:
            _disable_embeddings(error)
            return None


class SimpleKnowledgeBase:
    """轻量级 RAG 知识库：TF-IDF 关键词检索 + 云端或本地向量语义检索 + RRF 融合排序"""

    def __init__(self, use_db: bool = True) -> None:
        self.chunks: list[DocChunk] = []
        self._chunk_tokens: list[Counter[str]] = []
        # 三个列表下标一一对应：第 i 个片段 -> 第 i 个词频表 -> 第 i 个向量
        # 向量化失败时用空列表占位，保证下标不错位
        self._chunk_embeddings: list[list[float]] = []
        self.use_db = use_db and db.is_db_configured()

        # 启动时直接读取已保存的原文和向量，不需要重新生成向量
        # 加载失败时停止启动，避免误以为数据库为空而重复写入默认文档
        if self.use_db:
            for doc_name, chunk_id, content, embedding, file_url in db.fetch_all_chunks_with_embeddings():
                self.chunks.append(DocChunk(
                    doc_name=doc_name, chunk_id=chunk_id, content=content, file_url=file_url
                ))
                self._chunk_tokens.append(Counter(tokenize(content)))
                self._chunk_embeddings.append(embedding)

    def add_document(self, doc_name: str, text: str, file_url: str | None = None) -> int:
        pieces = split_text(text)
        if not pieces:
            return 0

        start_id = len(self.chunks)
        new_chunks = [
            DocChunk(doc_name=doc_name, chunk_id=start_id + i, content=piece, file_url=file_url)
            for i, piece in enumerate(pieces)
        ]

        # 1. 批量生成语义向量：每个片段变成 512 个小数
        vectors = _embed(pieces)

        # 2. 数据库模式下先持久化，成功后再更新内存，保证两边一致
        if self.use_db:
            if vectors is None and (_use_keyword_only() or _use_cloud_embedding()):
                # 关闭向量模型或未安装 fastembed 时仍然保存原文，向量字段写入 NULL
                db.insert_chunks([
                    (chunk.doc_name, chunk.chunk_id, chunk.content, None, chunk.file_url)
                    for chunk in new_chunks
                ])
            elif vectors is None:
                raise RuntimeError("向量模型不可用，无法生成 512 维向量，文档未保存到数据库")
            else:
                db.insert_chunks([
                    (chunk.doc_name, chunk.chunk_id, chunk.content, vector, chunk.file_url)
                    for chunk, vector in zip(new_chunks, vectors)
                ])

        # 3. 保存原文、分词结果和向量到内存
        for chunk in new_chunks:
            self.chunks.append(chunk)
            self._chunk_tokens.append(Counter(tokenize(chunk.content)))
        if vectors is None:
            self._chunk_embeddings.extend([] for _ in pieces)
        else:
            self._chunk_embeddings.extend(vectors)
        return len(pieces)

    def _keyword_rank(self, query: str) -> list[tuple[int, float]]:
        """关键词检索（原有 TF-IDF 逻辑）：看查询和片段有多少相同的词"""
        if not self.chunks:
            return []
        q_tokens = tokenize(query)
        if not q_tokens:
            return []

        n_docs = len(self.chunks)
        scores: list[tuple[int, float]] = []

        for idx, token_counts in enumerate(self._chunk_tokens):
            doc_len = sum(token_counts.values()) or 1
            score = 0.0
            for t in set(q_tokens):
                # TF：这个词在当前片段中出现得多不多
                tf = token_counts.get(t, 0) / doc_len
                if tf == 0:
                    continue
                # IDF：这个词在整个知识库里越稀有，权重越高
                df = sum(1 for c in self._chunk_tokens if t in c)
                idf = math.log((n_docs + 1) / (df + 1)) + 1.0
                score += tf * idf
            if score > 0:
                scores.append((idx, round(score, 4)))

        scores.sort(key=lambda x: x[1], reverse=True)
        return scores

    def _vector_rank(self, query: str) -> list[tuple[int, float]]:
        """向量检索：把查询也转成向量，比较它和每个片段的语义相似度"""
        if not self.chunks or not query.strip() or _use_keyword_only():
            return []
        if _embedding_unavailable and not _use_cloud_embedding():
            return []

        # 如果之前有片段没生成向量，在这里补齐
        missing = [i for i, v in enumerate(self._chunk_embeddings) if not v]
        if missing:
            recovered = _embed([self.chunks[i].content for i in missing])
            if recovered is None:
                return []
            for i, vector in zip(missing, recovered):
                self._chunk_embeddings[i] = vector

        query_vectors = _embed([query.strip()])
        if query_vectors is None:
            return []
        query_vector = query_vectors[0]

        if self.use_db:
            try:
                # 取回当前知识库的完整排名，交给后面的 RRF 与关键词排名融合
                rows = db.search_chunks_pgvector(query_vector, top_k=len(self.chunks))
                indices: dict[tuple[str, int, str], deque[int]] = defaultdict(deque)
                for idx, chunk in enumerate(self.chunks):
                    indices[(chunk.doc_name, chunk.chunk_id, chunk.content)].append(idx)

                db_scores: list[tuple[int, float]] = []
                for doc_name, chunk_id, content, similarity in rows:
                    matches = indices.get((doc_name, chunk_id, content))
                    if matches:
                        idx = matches.popleft()
                        if similarity > 0:
                            db_scores.append((idx, similarity))

                # 数据库中的片段与当前内存缓存不一致时，降级为本地向量检索
                if any(len(q) > 0 for q in indices.values()):
                    raise RuntimeError("数据库片段与内存缓存不一致")
                db_scores.sort(key=lambda x: x[1], reverse=True)
                return db_scores
            except Exception as error:
                logger.warning("pgvector 检索失败，已降级为本地向量检索（%s）", type(error).__name__)

        scores: list[tuple[int, float]] = []
        for idx, vector in enumerate(self._chunk_embeddings):
            # 两个向量都已归一化，点积就是余弦相似度：越接近 1，意思越相近
            similarity = sum(a * b for a, b in zip(query_vector, vector))
            if similarity > 0:
                scores.append((idx, similarity))

        scores.sort(key=lambda x: x[1], reverse=True)
        return scores

    def search(
        self,
        query: str,
        top_k: int = 3,
        mode: SearchMode = "hybrid",
    ) -> list[tuple[DocChunk, float]]:
        """搜索知识库。mode：keyword=关键词，vector=语义向量，hybrid=混合（默认）"""
        if mode not in ("hybrid", "keyword", "vector"):
            raise ValueError(f"不支持的检索模式：{mode}")
        if not self.chunks or not query.strip():
            return []

        if mode == "keyword" or _use_keyword_only():
            ranked = self._keyword_rank(query)
        else:
            vector_ranked = self._vector_rank(query)
            if not vector_ranked and _use_cloud_embedding():
                # 云端接口失败或没有相似向量时，直接返回完整的关键词检索结果
                ranked = self._keyword_rank(query)
            elif _embedding_unavailable and not _use_cloud_embedding():
                # 向量模型不可用：返回原来的关键词检索结果，保证服务不中断
                ranked = self._keyword_rank(query)
            elif mode == "vector":
                ranked = [(idx, round(score, 4)) for idx, score in vector_ranked]
            else:
                # RRF 融合：不直接比较两种检索的分数（量纲不同），只看排名
                # 名次从 1 开始，每张榜贡献 1 / (60 + 名次)，两边都靠前的片段总分更高
                rrf_scores: dict[int, float] = {}
                for ranking in (self._keyword_rank(query), vector_ranked):
                    for rank, (idx, _) in enumerate(ranking, start=1):
                        rrf_scores[idx] = rrf_scores.get(idx, 0.0) + 1.0 / (RRF_K + rank)
                # RRF 分数相同时，优先放语义相似度更高的片段
                vector_scores = dict(vector_ranked)
                fused = sorted(
                    rrf_scores.items(),
                    key=lambda x: (x[1], vector_scores.get(x[0], 0.0)),
                    reverse=True,
                )
                ranked = [(idx, round(score, 4)) for idx, score in fused]

        return [(self.chunks[idx], score) for idx, score in ranked[:top_k]]


if __name__ == "__main__":
    from prompts import DEFAULT_INTERVIEW_BANK

    # 只显示本模块的警告，避免第三方下载库输出大量请求日志
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
    import warnings
    warnings.filterwarnings("ignore", message=".*unauthenticated requests.*")

    kb = SimpleKnowledgeBase(use_db=False)
    # 把默认面经按段落分开入库，让 SSE、RAG、Agent、防幻觉四个主题各自成为独立片段，方便对比
    sections = [section.strip() for section in DEFAULT_INTERVIEW_BANK.split("\n\n") if section.strip()]
    ingest_start = time.perf_counter()
    for section in sections:
        title = section.split("】")[0].lstrip("【")
        kb.add_document(title, section)
    ingest_ms = (time.perf_counter() - ingest_start) * 1000

    print(f"已入库 {len(kb.chunks)} 个片段（含模型加载，耗时 {ingest_ms:.2f} ms）")
    if kb._chunk_embeddings and kb._chunk_embeddings[0]:
        active_model = _env("EMBEDDING_MODEL") if _use_cloud_embedding() else EMBEDDING_MODEL
        print(f"向量模型：{active_model}，维度：{len(kb._chunk_embeddings[0])}")
    else:
        print("向量模型不可用，当前只有关键词检索")

    queries = [
        ("查询 A（换一种说法）", "前端怎么实现打字机效果且不出现奇怪符号？"),
        ("查询 B（精确技术术语）", "RAG 混合检索 BM25 Rerank"),
    ]
    modes: list[SearchMode] = ["keyword", "vector", "hybrid"]

    for label, query in queries:
        print(f"\n===== {label}：{query} =====")
        for mode in modes:
            start = time.perf_counter()
            hits = kb.search(query, top_k=3, mode=mode)
            elapsed = (time.perf_counter() - start) * 1000
            print(f"[{mode}] ({elapsed:.2f} ms)")
            if not hits:
                print("  （没有命中结果）")
            for rank, (chunk, score) in enumerate(hits, start=1):
                print(f"  {rank}. [{score:.4f}] {chunk.doc_name}#{chunk.chunk_id}: {chunk.content[:45]}...")
