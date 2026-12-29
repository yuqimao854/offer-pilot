# OfferPilot — AI 简历诊断与模拟面试官

OfferPilot 是一个全栈 AI 求职助手，基于 React + TypeScript 和 Python + FastAPI 构建。它将简历诊断、混合检索（Hybrid Search）知识库、Agent + SSE 实时流式模拟面试，以及基于 Supabase PostgreSQL + `pgvector` 的云端持久化串联起来，帮助候选人针对目标岗位高效备战。

## 核心功能

- **简历 × JD 诊断**：基于 JSON Mode + Pydantic Schema 运行时校验与自动重试，生成匹配评分、优势、短板和改写建议，并强制附上 `source_quote` 简历原文依据防止幻觉。
- **双模式实时模拟面试**：
  - **Agent 流式模式（Agent + SSE）**：自主决策调用工具（检索面经、记录评分、回看短板），并通过 SSE 实时推送工具轨迹、RAG 引用来源、最新评分与面试官逐字回复，支持随时中止；
  - **轻量流式模式**：直接检索 RAG 并流式输出回复。
- **混合检索 RAG 知识库（Hybrid Search）**：支持上传/拖拽 `.pdf` / `.md` / `.txt`（单个文件不超过 10 MB）或粘贴文本，结合 **TF-IDF 关键词检索** 与 **本地 ONNX 向量检索（`fastembed` + `BAAI/bge-small-zh-v1.5`，512 维）**，使用 **RRF（Reciprocal Rank Fusion）** 融合排序并展示引用来源。
- **原文件云端归档（OSS）**：上传的文件原样保存到 **Supabase Storage**，手动粘贴的文字自动归档为 UTF-8 文件（默认 `.txt`）。文件地址记录在 `kb_chunks.file_url`，可在文档列表点击「查看原文件」；同名文档按独立文件分别展示。未配置对象存储时，仍可正常切块入库，但不保存原文件。
- **短期与长期记忆**：多轮对话超过 6 条时自动触发滑动窗口 + 摘要压缩（短期记忆）；面试评分与 512 维知识库向量持久化至 **Supabase PostgreSQL + `pgvector`**（未配置 `DATABASE_URL` 时自动回退至本地内存与 JSON 文件）。
- **自动化评测**：通过 `backend/eval.py` 量化检验 RAG 同义词召回率、结构化防幻觉与 Agent 工具调用准确率。

## 技术栈

| 层级 | 技术 |
| --- | --- |
| 前端 | React 19、TypeScript、Vite、原生 CSS |
| 后端 | Python 3.12、FastAPI、Pydantic、OpenAI 兼容 API |
| 检索与存储 | `fastembed`（`BAAI/bge-small-zh-v1.5` 512 维）、TF-IDF + RRF、PostgreSQL + `pgvector`（Supabase）、Supabase Storage、`psycopg`、`pypdf` |
| 工程化 | pnpm、uv、Docker Compose |

## 系统架构

```mermaid
flowchart LR
    API -->|原文件 / 手动笔记| OSS[(Supabase Storage OSS)]
    U[用户浏览器] --> FE[React + TypeScript 前端]
    FE -->|REST / SSE| API[FastAPI 后端]
    API --> P[提示词与 Pydantic 校验]
    P --> LLM[OpenAI 兼容大模型]
    API --> RAG[混合检索 RAG<br/>TF-IDF + bge-small-zh + RRF]
    API --> AG[面试 Agent ReAct 循环]
    AG --> LLM
    AG -->|检索工具| RAG
    AG -->|评分工具| PG[(Supabase PostgreSQL<br/>+ pgvector)]
    RAG -->|512 维向量 <=>| PG
    EV[自动化评测 eval.py] --> API
```

## 项目结构

```text
offer-pilot/
├── README.md
├── .gitignore
├── package.json                 # 一键启动与检查脚本
├── pnpm-lock.yaml
├── docker-compose.yml
├── backend/
│   ├── main.py                  # FastAPI 入口与路由
│   ├── storage.py               # Supabase Storage 原文件存储与正文提取
│   ├── db.py                    # Supabase PostgreSQL + pgvector 数据访问层
│   ├── schemas.py               # 请求与响应 Pydantic 数据结构
│   ├── prompts.py               # 默认知识库与提示词构建
│   ├── rag.py                   # 文档切块、TF-IDF + 向量 + RRF 混合检索
│   ├── agent.py                 # Agent ReAct 工具调用、SSE 流式与双层记忆
│   ├── eval.py                  # 自动化评测（含同义词召回、防幻觉与工具调用）
│   ├── .env.example
│   ├── pyproject.toml
│   ├── uv.lock
│   ├── Dockerfile
│   └── .dockerignore
└── frontend/
    ├── index.html
    ├── package.json
    ├── Dockerfile
    ├── .env.example
    └── src/
        ├── main.tsx             # 前端入口
        ├── App.tsx              # 页面组装与共享状态
        ├── api/client.ts        # REST 与 SSE 请求封装
        ├── components/          # 11 个独立功能面板与通用组件
        ├── constants/samples.ts # 示例 JD 与简历
        ├── hooks/               # 面试流与工作区数据 Hooks
        ├── styles/app.css       # 全局现代 SaaS 设计系统
        └── types/index.ts       # TypeScript 类型定义
```

## 本地快速启动

需要 Node.js 22、pnpm 10、Python 3.12 和 uv。

1. 安装依赖（在项目根目录执行）：

```bash
pnpm install
pnpm --dir frontend install
cd backend && uv sync && cd ..
```

2. 配置环境变量。首次使用且尚无 `backend/.env` 时创建配置文件，并填写以下变量：

```bash
cp backend/.env.example backend/.env
```

   - `LLM_API_KEY`：模型服务密钥。
   - `LLM_BASE_URL`：OpenAI 兼容接口地址。
   - `LLM_MODEL`：模型名称，默认 `gpt-4o-mini`。
   - `DATABASE_URL`（可选）：Supabase PostgreSQL **Session pooler** 连接串；配置后自动启用云端 `pgvector` 与评分表持久化，不配置则使用本地内存 + JSON 文件。

   - `SUPABASE_URL`、`SUPABASE_SERVICE_ROLE_KEY`（可选）：启用 Supabase Storage 所需配置。密钥仅用于后端，不要提交到 Git。
   - `SUPABASE_BUCKET`（可选）：存储桶名称，默认 `offer-pilot-files`。使用下方公开预览方式时，需创建公开存储桶，任何拿到文件链接的人都能查看文件。
   - 已有数据库需执行一次：`alter table kb_chunks add column if not exists file_url text;`

3. 启动前后端：

```bash
pnpm dev
```

   打开 [http://localhost:5173](http://localhost:5173)。后端默认运行在 [http://127.0.0.1:8000](http://127.0.0.1:8000)，交互式 API 文档见 [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)。

如需连接其他后端地址，可创建 `frontend/.env.local`，设置 `VITE_API_BASE=https://your-api.example.com`，然后重启开发服务器或重新构建前端。

## 检查与评测

```bash
# 在根目录检查前端并构建
pnpm check

# 单独运行混合检索对比演示（keyword vs vector vs hybrid）
cd backend && uv run python rag.py

# 运行完整自动化评测（会产生模型 API 调用）
cd backend && uv run python eval.py
```

## 评测结果

| 评测项 | 结果 | 耗时 | 说明 |
| --- | --- | --- | --- |
| RAG Recall@2（含同义词用例） | 100%（5/5） | 平均 3.84 ms | 覆盖「打字机效果 → SSE 流式输出」同义语义召回 |
| M1 Schema & Anti-Hallucination | 100%（1/1） | 28.58 s | 通过 Pydantic 结构校验，零编造百分比（思考模型） |
| M4 Agent Tool Calling | 100%（1/1） | 5.46 s | 成功自主触发 `record_score` 工具 |

注：Agent 评测使用独立临时文件保存评分，不会污染云端正式评分档案。

## API 一览

| 方法 | 路径 | 功能 |
| --- | --- | --- |
| GET | `/health` | 健康检查（返回当前存储引擎 `supabase-pgvector` 或 `local-memory`） |
| POST | `/api/analyze` | 简历与 JD 匹配诊断 |
| POST | `/api/interview/stream` | 轻量 SSE 流式模拟面试（仅 RAG 检索，不调工具） |
| POST | `/api/interview/agent` | Agent 模拟面试（非流式 JSON，保留用于自动化评测） |
| POST | `/api/interview/agent/stream` | Agent + SSE：实时推送工具轨迹、检索来源、评分和面试官逐字回复 |
| GET | `/api/kb/docs` | 获取知识库文档列表 |
| POST | `/api/kb/docs` | 添加手动输入的文档，归档到 OSS 并生成 512 维向量入库 |
| POST | `/api/kb/upload` | 上传 PDF / MD / TXT 文件（`file`，可选自定义名称 `doc_name`），保存原文件并提取正文入库 |
| GET | `/api/memory/scores` | 获取历史评分档案 |
| DELETE | `/api/memory/scores` | 清空历史评分档案 |

## Docker 部署

安装 Docker 并准备好 `backend/.env` 后，在项目根目录执行：

```bash
[ -f backend/memory_store.json ] || echo '[]' > backend/memory_store.json
docker compose up --build
```

部署到远程服务器时，可在构建前端前指定后端地址：

```bash
VITE_API_BASE=https://your-api.example.com docker compose up --build
```

## 当前限制与后续规划

- 当前版本面向单用户场景，公开部署给多用户前可接入 Supabase Auth 实现用户登录与按 `user_id` 隔离数据。
- M1 简历诊断使用思考模型时延迟较长，后续可通过 Model Routing 路由至轻量快模型将响应压至 3 秒内。

## 界面设计参考

- [Intervex](https://github.com/ibtesaamaslam/Intervex)：模拟面试工作区、评分环与表现概览。
- [Resume Matcher](https://github.com/srbhr/Resume-Matcher)：针对岗位 JD 编辑简历并审阅改写建议。
- [AI-Interviewer](https://github.com/vineet-777/AI-Interviewer)：React + TypeScript 模拟面试、即时反馈与历史记录。
