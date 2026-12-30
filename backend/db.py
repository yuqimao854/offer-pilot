"""OfferPilot 数据库层：连接 Supabase PostgreSQL，读写知识库和面试评分。

未配置 DATABASE_URL 时，应用继续使用原来的本地内存 + JSON 文件存储。
"""

import json
import logging
import math
import os
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# 固定读取本文件同目录下的 backend/.env，无论从哪个目录启动都能找到配置
load_dotenv(Path(__file__).resolve().parent / ".env")


def is_db_configured() -> bool:
    """是否配置了云端数据库"""
    return bool(os.getenv("DATABASE_URL", "").strip())


def get_conn():
    """创建数据库连接。配合 with 使用：成功自动提交，出错自动回滚，结束后关闭连接。"""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("未配置 DATABASE_URL")

    # 延迟导入：本地离线模式不依赖数据库驱动
    import psycopg

    try:
        # prepare_threshold=None：关闭预处理语句，兼容 Supabase 的各种连接池
        return psycopg.connect(url, connect_timeout=10, prepare_threshold=None)
    except psycopg.Error as error:
        # 不输出原始连接串，避免密码进入日志或接口返回
        raise RuntimeError(
            f"连接数据库失败（{type(error).__name__}），请检查网络、DATABASE_URL 和数据库密码"
        ) from None


def _to_pgvector(vec: list[float]) -> str:
    """把 Python 向量转成 pgvector 能识别的文本格式：[0.123456,-0.654321,...]"""
    values = [float(x) for x in vec]
    if len(values) != 512 or not all(math.isfinite(x) for x in values):
        raise ValueError("向量必须包含 512 个有限数值")
    return "[" + ",".join(str(x) for x in values) + "]"


# ============== 知识库切块表 kb_chunks ==============

def fetch_all_chunks() -> list[tuple[str, int, str]]:
    """按入库顺序读取所有知识库片段：(doc_name, chunk_id, content)"""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT doc_name, chunk_id, content FROM kb_chunks ORDER BY id"
        ).fetchall()
    return [(row[0], row[1], row[2]) for row in rows]


def fetch_all_chunks_with_embeddings() -> list[tuple[str, int, str, list[float], str | None]]:
    """读取所有片段、已保存的向量和原文件地址，启动时无需重新调用向量模型"""
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT doc_name, chunk_id, content, embedding::text,
                   to_jsonb(kb_chunks) ->> 'file_url'
            FROM kb_chunks ORDER BY id
            """
        ).fetchall()
    # 旧文档或尚未添加 file_url 列的数据库，原文件地址为 None
    return [
        (row[0], row[1], row[2], [float(x) for x in json.loads(row[3])] if row[3] is not None else [],
         row[4] if len(row) > 4 else None)
        for row in rows
    ]


def insert_chunks(
    rows: list[tuple[str, int, str, list[float] | None]]
    | list[tuple[str, int, str, list[float] | None, str | None]],
) -> None:
    """在同一个事务里批量写入一篇文档的所有片段、向量和原文件地址"""
    if not rows:
        return
    params = [
        (row[0], row[1], row[2], _to_pgvector(row[3]) if row[3] is not None else None, row[4] if len(row) > 4 else None)
        for row in rows
    ]
    with get_conn() as conn:
        with conn.cursor() as cur:
            if any(param[3] is None for param in params):
                # 早期数据库要求向量非空；首次保存降级文档时放宽限制，不修改已有数据
                cur.execute(
                    """
                    SELECT attnotnull FROM pg_attribute
                    WHERE attrelid = 'kb_chunks'::regclass AND attname = 'embedding'
                    """
                )
                constraint = cur.fetchone()
                if constraint and constraint[0]:
                    cur.execute("ALTER TABLE kb_chunks ALTER COLUMN embedding DROP NOT NULL")
                    logger.info("已允许 kb_chunks.embedding 保存 NULL，以降级模式保存文档")
            if any(param[4] is not None for param in params):
                cur.executemany(
                    """
                    INSERT INTO kb_chunks (doc_name, chunk_id, content, embedding, file_url)
                    VALUES (%s, %s, %s, %s::vector, %s)
                    """,
                    params,
                )
            else:
                # 手动粘贴的文字和默认文档没有原文件，file_url 保持默认值 NULL
                cur.executemany(
                    """
                    INSERT INTO kb_chunks (doc_name, chunk_id, content, embedding)
                    VALUES (%s, %s, %s, %s::vector)
                    """,
                    [param[:4] for param in params],
                )


def search_chunks_pgvector(
    query_vec: list[float], top_k: int = 10
) -> list[tuple[str, int, str, float]]:
    """在 PostgreSQL 内做语义检索：<=> 是余弦距离，1 - 余弦距离 = 余弦相似度"""
    vector = _to_pgvector(query_vec)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT doc_name, chunk_id, content, 1 - (embedding <=> %s::vector) AS similarity
            FROM kb_chunks
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
            (vector, vector, top_k),
        ).fetchall()
    return [
        (row[0], row[1], row[2], float(row[3]) if row[3] is not None else 0.0)
        for row in rows
    ]


# ============== 长期记忆评分表 interview_scores ==============

def fetch_scores() -> list[dict]:
    """读取全部面试评分，返回和原来 JSON 文件相同的格式"""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT topic, score, comment, created_at FROM interview_scores ORDER BY id"
        ).fetchall()
    return [
        {
            "topic": row[0],
            "score": row[1],
            "comment": row[2],
            "time": row[3] if isinstance(row[3], str) else str(row[3]),
        }
        for row in rows
    ]


def insert_score(topic: str, score: int, comment: str, created_at: str) -> None:
    """新增一条面试评分（参数化查询，防止 SQL 注入）"""
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO interview_scores (topic, score, comment, created_at)
            VALUES (%s, %s, %s, %s)
            """,
            (topic, score, comment, created_at),
        )


def clear_scores() -> None:
    """清空全部面试评分"""
    with get_conn() as conn:
        conn.execute("DELETE FROM interview_scores")
