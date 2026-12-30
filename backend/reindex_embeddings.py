"""重新计算 Supabase 知识库中所有片段的向量。

不同模型生成的向量处于不同的坐标系，切换模型后必须重算全部旧向量。
用法（在 backend/ 目录下）：
    EMBEDDING_MODEL=text-embedding-v4 uv run python reindex_embeddings.py
"""

import logging
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

# 先加载 backend/.env；已在命令行设置的环境变量优先级更高
load_dotenv(Path(__file__).resolve().parent / ".env")

import db
import rag

logger = logging.getLogger(__name__)


def reindex() -> tuple[int, str]:
    """先生成全部新向量，再在同一个事务中写入；任何一步失败都保留原数据"""
    if not db.is_db_configured():
        raise RuntimeError("未配置 DATABASE_URL，无法重新计算数据库中的向量")

    backend = rag.get_embedding_status()
    if rag._use_keyword_only():
        raise RuntimeError("当前没有可用的向量模型，请设置 EMBEDDING_MODEL 或启用本地 fastembed")

    if rag._use_cloud_embedding() and int(rag._env("EMBEDDING_DIMENSIONS") or "512") != 512:
        raise RuntimeError("kb_chunks.embedding 要求 512 维向量，请设置 EMBEDDING_DIMENSIONS=512")

    # 1. 只读取片段编号和原文，读完立即关闭连接，避免网络请求期间占用数据库事务
    with db.get_conn() as conn:
        rows = conn.execute("SELECT id, content FROM kb_chunks ORDER BY id").fetchall()

    print(f"读取到 {len(rows)} 条知识片段，使用向量后端：{backend}")

    # 2. 每批最多 10 条（DashScope text-embedding-v4 的单次请求上限）
    #    所有批次都放在内存里，全部成功后才开始写数据库
    params: list[tuple[str, int]] = []
    for start in range(0, len(rows), rag.EMBEDDING_BATCH_SIZE):
        batch = rows[start:start + rag.EMBEDDING_BATCH_SIZE]
        vectors = rag._embed([content for _, content in batch])
        if vectors is None or len(vectors) != len(batch):
            raise RuntimeError(
                f"第 {start // rag.EMBEDDING_BATCH_SIZE + 1} 批向量生成失败，数据库未修改"
            )
        for (row_id, _), vector in zip(batch, vectors):
            params.append((db._to_pgvector(vector), row_id))
        print(f"已生成 {len(params)}/{len(rows)} 条向量")

    # 3. with 正常结束时自动提交；抛出异常时自动回滚，不会出现新旧向量混合
    with db.get_conn() as conn:
        with conn.cursor() as cur:
            # 短暂阻止其他写入，但仍允许其他请求读取；提交或回滚后自动解锁
            cur.execute("LOCK TABLE kb_chunks IN SHARE ROW EXCLUSIVE MODE")
            current = cur.execute("SELECT id, content FROM kb_chunks ORDER BY id").fetchall()
            if current != rows:
                # 生成向量期间有人新增、删除或修改了片段，放弃本次更新，重新运行即可
                raise RuntimeError("生成向量期间知识库发生了变化，数据库未修改，请重新运行本脚本")
            if rag.get_embedding_status() != backend:
                raise RuntimeError("生成向量期间向量后端发生了变化，数据库未修改")
            if params:
                cur.executemany(
                    "UPDATE kb_chunks SET embedding = %s::vector WHERE id = %s",
                    params,
                )

    # 只有事务提交成功后才报告更新数量
    return len(params), backend


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    started = time.perf_counter()
    try:
        updated, backend = reindex()
    except RuntimeError as error:
        # 本脚本和 db.py 抛出的 RuntimeError 只包含安全的提示信息
        print(f"重新计算失败：{error}（耗时 {time.perf_counter() - started:.2f} 秒）", file=sys.stderr)
        return 1
    except Exception as error:
        # 其他异常不输出原始内容，防止连接串或密钥进入日志
        print(
            f"重新计算失败（{type(error).__name__}），耗时 {time.perf_counter() - started:.2f} 秒",
            file=sys.stderr,
        )
        return 1

    print(
        f"重新计算完成：共更新 {updated} 条知识片段；"
        f"向量后端：{backend}；耗时：{time.perf_counter() - started:.2f} 秒"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
