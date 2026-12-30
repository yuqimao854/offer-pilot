# OfferPilot — AI 简历诊断与模拟面试官

**[OfferPilot 在线体验](https://offer-pilot-three.vercel.app/)**

OfferPilot 是一个全栈 AI 求职助手，基于 React + TypeScript 和 Python + FastAPI 构建。它将简历诊断、混合检索（Hybrid Search）知识库、Agent + SSE 实时流式模拟面试，以及基于 Supabase PostgreSQL + `pgvector` 的云端持久化串联起来，帮助候选人针对目标岗位高效备战。

## 核心功能

- **简历 × JD 诊断**：基于 JSON Mode + Pydantic Schema 运行时校验与自动重试，生成匹配评分、优势、短板和改写建议，并强制附上 `source_quote` 简历原文依据防止幻觉。
- **双模式实时模拟面试**：
  - **Agent 流式模式（Agent + SSE）**：自主决策调用工具（检索面经、记录评分、回看短板），并通过 SSE 实时推送工具轨迹、RAG 引用来源、最新评分与面试官逐字回复，支持随时中止；
  - **轻量流式模式**：直接检索 RAG 并流式输出回复。
- **混合检索 RAG 知识库（Hybrid Search）**：支持上传/拖拽 `.pdf` / `.md` / `.txt`（单个文件不超过 10 MB）或粘贴文本，结合 **TF-IDF 关键词检索** 与 **语义向量检索（云端 OpenAI 兼容 Embedding API，如阿里云百炼 `text-embedding-v4`；或本地 ONNX `fastembed` + `BAAI/bge-small-zh-v1.5`，均为 512 维）**，使用 **RRF（Reciprocal Rank Fusion）** 融合排序并展示引用来源。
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
    API --> RAG[混合检索 RAG<br/>TF-IDF + 云端/本地向量 + RRF]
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
├── vercel.toml                  # Vercel 前后端同域部署配置
├── docker-compose.yml
├── backend/
│   ├── main.py                  # FastAPI 入口与路由
│   ├── llm_router.py            # 按任务选择模型和思考模式
│   ├── storage.py               # Supabase Storage 原文件存储与正文提取
│   ├── db.py                    # Supabase PostgreSQL + pgvector 数据访问层
│   ├── schemas.py               # 请求与响应 Pydantic 数据结构
│   ├── prompts.py               # 默认知识库与提示词构建
│   ├── rag.py                   # 文档切块、TF-IDF + 向量 + RRF 混合检索
│   ├── reindex_embeddings.py    # 切换向量模型后重新计算数据库中的向量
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
cd backend && uv sync --extra local-embedding && cd ..
```

   `fastembed` 是可选依赖。`uv sync --extra local-embedding` 会安装它，启用完整的本地向量检索（TF-IDF + 向量混合检索）。只运行 `uv sync` 则只安装基础依赖，自动使用 TF-IDF 关键词检索。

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

未设置 `VITE_API_BASE` 时，前端开发模式（`pnpm dev`）默认连接 `http://127.0.0.1:8000`，生产构建默认请求同一域名下的 `/api/...` 和 `/health`。
如需连接其他后端地址，可创建 `frontend/.env.local`，设置 `VITE_API_BASE=https://your-api.example.com`，然后重启开发服务器或重新构建前端。

## 检查与评测

```bash
# 在根目录检查前端并构建
pnpm check

# 单独运行混合检索对比演示（keyword vs vector vs hybrid）
cd backend && uv run --extra local-embedding python rag.py

# 运行完整自动化评测（会产生模型 API 调用）
cd backend && uv run --extra local-embedding python eval.py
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
| GET | `/health` | 健康检查（返回当前存储引擎、模型路由和向量检索状态） |
| POST | `/api/analyze` | 简历与 JD 匹配诊断 |
| POST | `/api/interview/stream` | 轻量 SSE 流式模拟面试（仅 RAG 检索，不调工具） |
| POST | `/api/interview/agent` | Agent 模拟面试（非流式 JSON，保留用于自动化评测） |
| POST | `/api/interview/agent/stream` | Agent + SSE：实时推送工具轨迹、检索来源、评分和面试官逐字回复 |
| GET | `/api/kb/docs` | 获取知识库文档列表 |
| POST | `/api/kb/docs` | 添加手动输入的文档，归档到 OSS 并生成 512 维向量入库 |
| POST | `/api/kb/upload` | 上传 PDF / MD / TXT 文件（`file`，可选自定义名称 `doc_name`），保存原文件并提取正文入库 |
| GET | `/api/memory/scores` | 获取历史评分档案 |
| DELETE | `/api/memory/scores` | 清空历史评分档案 |

## 模型与思考模式路由

`backend/llm_router.py` 按任务选择模型：

- **快速通道**：简历诊断（`analyze`）和历史对话摘要（`summary`）使用 `LLM_FAST_MODEL`，未配置时回退到 `LLM_MODEL`。支持切换思考模式的通义千问模型默认关闭深度思考；其他模型不发送该私有参数。
- **主通道**：模拟面试（`interview`）使用 `LLM_MODEL`，保留模型默认的思考行为。
- `LLM_FAST_DISABLE_THINKING=false` 可让快速通道恢复模型默认行为。
- `POST /api/analyze` 通过 `X-OfferPilot-Model` 和 `X-OfferPilot-Latency-Ms` 响应头返回本次使用的模型和耗时。

## 云端 Embedding API

设置 `EMBEDDING_MODEL=text-embedding-v4` 后，后端调用 OpenAI 兼容接口生成向量，每次请求最多 10 条文本。`EMBEDDING_DIMENSIONS` 默认为 `512`，与数据库的 `kb_chunks.embedding vector(512)` 一致。

- 默认复用 `LLM_API_KEY` 和 `LLM_BASE_URL`。使用阿里云百炼（DashScope）时，只需增加 `EMBEDDING_MODEL`。
- 如需使用其他向量服务，可设置 `EMBEDDING_API_KEY` 和 `EMBEDDING_BASE_URL`；使用不同服务商时请同时设置这两项，避免把大模型密钥发送给其他服务商。
- 优先级：云端 Embedding API → 本地 `fastembed` → TF-IDF 关键词检索。云端接口调用失败时，本次检索临时降级为 TF-IDF，新上传的文档仍会保存原文（向量为 `NULL`），下次请求会再次尝试云端接口。
- `/health` 返回的 `embedding` 为 `api:text-embedding-v4` 表示已配置云端向量模型。

### 切换向量模型后重建索引

不同模型生成的向量不能直接比较。切换模型（包括从本地 `fastembed` 切换到云端 API，或反向切换）后，请在本地 `backend/` 目录运行：

```bash
cd backend
EMBEDDING_MODEL=text-embedding-v4 uv run python reindex_embeddings.py
```

脚本会重新计算 `kb_chunks` 中所有片段的向量，只更新 `embedding` 字段，不修改原文和原文件。所有向量生成成功后，在同一个事务中写入数据库；失败时保留原有数据。运行前请暂停上传文档。

本地和 Vercel 如果连接同一个数据库，必须配置相同的 `EMBEDDING_MODEL` 和维度。重建完成后重启本地后端；Vercel 添加环境变量后需重新部署。

## 低内存降级

未启用云端 Embedding API 时，`fastembed` 是可选依赖。默认 `DISABLE_LOCAL_EMBEDDING=false`：安装了 `fastembed` 时使用 TF-IDF + `fastembed` 混合检索；未安装时（例如 Vercel 默认部署）自动使用 TF-IDF 关键词检索，无需额外配置。在 Render Free 等 512MB 内存的云容器上，可设置 `DISABLE_LOCAL_EMBEDDING=true`（也接受 `1` 或 `yes`）并重新部署/重启：后端不会加载 `fastembed`，检索降级为 TF-IDF 关键词检索。原文件仍保存到 Supabase Storage，新文档的文字片段仍写入 PostgreSQL，向量字段为 `NULL`。

现有数据库的 `kb_chunks.embedding` 如果是非空列，后端会在首次以降级模式写入文档时自动取消该列的非空限制（`ALTER TABLE kb_chunks ALTER COLUMN embedding DROP NOT NULL`），保留已有数据；数据库用户需要拥有修改表结构的权限。重新启用向量检索后，缺少的向量会在检索时在内存中补算。可通过 `GET /health` 的 `embedding` 字段（`api:<模型名>` 表示云端 API，`fastembed` 表示本地模型可用，`disabled` 表示主动关闭，`unavailable` 表示未安装或加载失败）和 `model_routing` 查看当前配置。

## 公网部署

### Vercel 一键全栈免费部署（免绑卡、前后端同域 `vercel.toml`，推荐）

使用 Vercel Hobby 免费版即可部署，无需绑定银行卡。根目录的 [`vercel.toml`](./vercel.toml) 将 Vite 前端和 FastAPI 后端放进**同一个 Vercel 项目**：`/api/*` 和 `/health` 交给后端，其余路径交给前端。Vercel Services 目前为 Beta 功能，所有套餐均可使用。

1. 准备好 Supabase PostgreSQL（启用 `pgvector` 并创建 `kb_chunks` 和 `interview_scores` 数据表）和 Storage 存储桶。
2. 使用 [Vercel](https://vercel.com/new) 的 Hobby 账号，通过 GitHub 登录，导入 `yuqimao854/offer-pilot`。
3. **Root Directory 保持仓库根目录 `./`**，不要改成 `frontend` 或 `backend`，因为根目录的 `vercel.toml` 已定义两个服务。构建命令和输出目录保持默认，不要单独覆盖。
4. 在导入页面的 **Environment Variables** 中添加以下变量（部署后可在 **Project Settings → Environment Variables** 修改，修改后需重新部署）：

| 变量 | 是否必填 | 填写内容 |
| --- | --- | --- |
| `LLM_API_KEY` | 必填 | 模型服务密钥 |
| `LLM_BASE_URL` | 必填 | OpenAI 兼容接口地址，与本地配置一致 |
| `LLM_MODEL` | 必填 | 主模型名称，与本地配置一致 |
| `DATABASE_URL` | 必填 | Supabase PostgreSQL **Session pooler** 连接串 |
| `SUPABASE_URL` | 保存原文件时必填 | Supabase Project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | 保存原文件时必填 | Supabase Secret key 或 service_role key |
| `SUPABASE_BUCKET` | 可选 | 默认 `offer-pilot-files` |
| `LLM_FAST_MODEL` | 可选 | 快速任务使用的模型；不填则使用 `LLM_MODEL` |
| `LLM_FAST_DISABLE_THINKING` | 可选 | 默认 `true`，在支持的模型上关闭快速任务的深度思考 |
| `EMBEDDING_MODEL` | 可选（推荐） | 使用阿里云百炼时填 `text-embedding-v4`，启用云端语义向量与 TF-IDF 混合检索，默认复用 `LLM_API_KEY` 和 `LLM_BASE_URL` |
| `EMBEDDING_DIMENSIONS` | 可选 | 默认 `512` |
| `EMBEDDING_API_KEY`、`EMBEDDING_BASE_URL` | 可选 | 仅在云端向量使用独立服务时填写；留空则分别使用 `LLM_API_KEY`、`LLM_BASE_URL` |

   启用或切换云端向量模型时，先在本地运行 [`reindex_embeddings.py`](./backend/reindex_embeddings.py) 重建已有向量（见上文「切换向量模型后重建索引」），并让本地 `backend/.env` 使用相同的向量模型，然后在 Vercel 重新部署。

   以上变量请直接填写到 Vercel，不要把 `backend/.env` 提交到 Git。**不要添加 `VITE_API_BASE`**，生产构建会自动使用同域接口；也不要给后端密钥添加 `VITE_` 前缀，否则可能被打包进前端。

5. 点击 **Deploy**。部署完成后访问 `https://你的域名.vercel.app/health`，应返回 `"status": "ok"` 和 `"storage": "supabase-pgvector"`，再打开网站测试简历诊断和模拟面试。之后推送到 `main` 分支会自动触发部署。

注意事项：

- Vercel 默认不安装可选的 `fastembed`，以减小函数体积。配置 `EMBEDDING_MODEL=text-embedding-v4` 后使用云端混合检索，`/health` 返回 `"embedding": "api:text-embedding-v4"`；未配置时自动降级为 TF-IDF 关键词检索，`/health` 返回 `"embedding": "unavailable"`。本地使用 `uv sync --extra local-embedding` 也可运行本地向量模型，但与线上共用数据库时应保持相同的向量模型。
- 必须配置 `DATABASE_URL`：知识库和面试评分保存到 Supabase，运行时不写入本地 `memory_store.json`。Vercel 的函数文件系统基本只读，本地文件也不会在不同实例之间持久保存。
- Vercel 函数默认接受的请求体最大为 **4.5 MB**，比应用本身的 10 MB 上传限制更小。线上请上传 4 MB 以下的文件，或分次粘贴文本。
- 当前应用没有用户登录。公开部署后，任何拿到网址的人都可能读取、添加或删除知识库和评分，并消耗模型 API 额度；请勿在公开站点上传含敏感个人信息的简历。

### 备选方案：Docker / Render

如果需要长期运行的服务器或完整向量检索，可以使用以下备选方案。

#### Docker 部署

Docker 镜像默认安装 `fastembed`，可按需设置 `DISABLE_LOCAL_EMBEDDING=true` 关闭向量检索。安装 Docker 并准备好 `backend/.env` 后，在项目根目录执行：

```bash
[ -f backend/memory_store.json ] || echo '[]' > backend/memory_store.json
docker compose up --build
```

部署到远程服务器时，可在构建前端前指定后端地址：

```bash
VITE_API_BASE=https://your-api.example.com docker compose up --build
```

#### Render + 独立 Vercel 前端部署

先准备好已有的 Supabase PostgreSQL（启用 `pgvector` 并创建数据表）和 Storage 存储桶。

**Render 后端**

1. Render 可能要求绑定银行卡。新建 **Web Service**，连接 GitHub 仓库 `main` 分支，选择 **Free**。
2. **Root Directory** 填 `backend`，**Language / Runtime** 选 **Docker**，Dockerfile 为 `./Dockerfile`。Render 使用 Dockerfile 构建和启动，无需另填构建或启动命令；容器监听 `0.0.0.0` 和 Render 提供的 `PORT`。
3. 在 **Environment** 中添加：
   - `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`：模型服务配置。
   - `LLM_FAST_MODEL`、`LLM_FAST_DISABLE_THINKING`（可选）：模型路由配置。
   - `DATABASE_URL`：使用 Supabase **Session pooler** 连接串，确保重启后数据不丢失。
   - `SUPABASE_URL`、`SUPABASE_SERVICE_ROLE_KEY`、`SUPABASE_BUCKET`：对象存储配置。
   - `DISABLE_LOCAL_EMBEDDING=true`：免费版推荐开启降级。
4. **Health Check Path**（可选）填 `/health`。部署后访问 `https://你的后端域名/health` 检查状态。
5. 若改用原生 **Python 3**，项目没有 `requirements.txt`，需手动设置构建命令 `uv sync --frozen --no-dev` 和启动命令 `exec .venv/bin/uvicorn main:app --host 0.0.0.0 --port $PORT`（Python 3.12 由 `.python-version` 指定）。推荐直接使用 Docker。

**Vercel 前端（仅前端）**

1. 导入同一个 GitHub 仓库，**Root Directory** 填 `frontend`，**Framework Preset** 选 **Vite**。
2. **Install Command** 填 `pnpm install --frozen-lockfile`，**Build Command** 填 `pnpm build`，**Output Directory** 填 `dist`。
3. 添加环境变量 `VITE_API_BASE`，值为 Render 后端的 HTTPS 地址（末尾斜杠可有可无），然后 Deploy。修改该变量后需要重新部署前端。不要把任何后端密钥填入前端环境变量。
4. 后端已启用 CORS，前端可跨域调用 Render API。

## 当前限制与后续规划

- 当前版本面向单用户场景，公开部署给多用户前可接入 Supabase Auth 实现用户登录与按 `user_id` 隔离数据。
- 关闭深度思考会缩短响应时间，但复杂任务可能需要更深入的推理；可通过模型路由配置在速度与质量之间权衡。

## 界面设计参考

- [Intervex](https://github.com/ibtesaamaslam/Intervex)：模拟面试工作区、评分环与表现概览。
- [Resume Matcher](https://github.com/srbhr/Resume-Matcher)：针对岗位 JD 编辑简历并审阅改写建议。
- [AI-Interviewer](https://github.com/vineet-777/AI-Interviewer)：React + TypeScript 模拟面试、即时反馈与历史记录。
