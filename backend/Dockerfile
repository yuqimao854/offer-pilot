FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra local-embedding

COPY . .
EXPOSE 8000
# 容器内使用已安装的 .venv，启动时不再重新同步依赖
# Render 会动态分配 PORT；本地未设置时默认使用 8000
CMD ["sh", "-c", "exec uv run --no-sync uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
