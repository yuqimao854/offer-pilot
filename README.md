# OfferPilot — AI 简历诊断与模拟面试官

OfferPilot 是一个全栈 AI 求职助手，基于 React + TypeScript 和 Python + FastAPI 构建。它将简历诊断、知识库检索、模拟面试和长期评分档案串联起来，帮助候选人针对目标岗位进行准备。

## 核心功能

- **简历 × JD 诊断**：通过结构化输出生成匹配评分、优势、短板和改写建议，并附上简历原文依据。
- **双模式模拟面试**：Agent 流式模式（Agent + SSE）自主调用工具检索面经、记录评分，并实时推送工具轨迹、评分和面试官回复；轻量流式模式仅检索 RAG 并实时返回回复。
- **RAG 面经知识库**：支持上传 `.md` / `.txt` 或粘贴文本，使用 TF-IDF 检索相关片段并展示引用来源。
- **短期与长期记忆**：对话超过 6 条时压缩早期内容；面试评分写入 JSON 文件，重启后保留。
- **自动化评测**：通过 `backend/eval.py` 检查检索、结构化输出和工具调用。

## 技术栈

| 层级 | 技术 |
| --- | --- |
| 前端 | React 19、TypeScript、Vite、原生 CSS |
| 后端 | Python 3.12、FastAPI、Pydantic、OpenAI 兼容 API |
| 工程化 | pnpm、uv、Docker Compose |

## 系统架构

```mermaid
flowchart LR
    U[用户浏览器] --> FE[React + TypeScript 前端]
    FE -->|REST / SSE| API[FastAPI 后端]
    API --> P[提示词与数据校验]
    P --> LLM[OpenAI 兼容大模型]
    API --> RAG[TF-IDF 面经知识库]
    API --> AG[面试 Agent 循环]
    AG --> LLM
    AG -->|检索工具| RAG
    AG -->|评分工具| MEM[(memory_store.json)]
    EV[自动化评测] --> API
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
│   ├── schemas.py               # 请求与响应数据结构
│   ├── prompts.py               # 默认知识库与提示词构建
│   ├── rag.py                   # 文档切块与 TF-IDF 检索
│   ├── agent.py                 # Agent 工具调用与记忆
│   ├── eval.py                  # 自动化评测
│   ├── memory_store.json        # 本地评分档案（不提交）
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
        ├── components/          # 各功能面板与通用组件
        │   ├── Header.tsx
        │   ├── AnalyzePanel.tsx
        │   ├── MatchReport.tsx
        │   ├── InterviewPanel.tsx
        │   ├── ChatMessage.tsx
        │   ├── KnowledgeBasePanel.tsx
        │   ├── MemoryPanel.tsx
        │   ├── MarkdownText.tsx
        │   └── ...
        ├── constants/samples.ts # 示例 JD 与简历
        ├── hooks/               # 面试与共享数据逻辑
        ├── styles/app.css       # 全局设计系统
        └── types/index.ts       # TypeScript 类型
```

## 本地快速启动

需要 Node.js 22、pnpm 10、Python 3.12 和 uv。

1. 安装依赖（在项目根目录执行）：

```bash
pnpm install
pnpm --dir frontend install
cd backend && uv sync && cd ..
```

2. 配置模型。首次使用且尚无 `backend/.env` 时创建配置文件，并填写以下变量；已配置过的环境请保留现有文件。

```bash
cp backend/.env.example backend/.env
```

   - `LLM_API_KEY`：模型服务密钥。
   - `LLM_BASE_URL`：OpenAI 兼容接口地址。
   - `LLM_MODEL`：模型名称，默认 `gpt-4o-mini`。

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

# 运行真实模型评测（会产生模型 API 调用）
cd backend
uv run python eval.py
```

## 评测结果

以下为一次本地小样本评测的实际结果：

| 评测项 | 结果 | 耗时 | 说明 |
| --- | --- | --- | --- |
| RAG Recall@2 | 100%（4/4） | 平均 0.03 ms | 4 个检索问题均在前 2 条结果中命中预期关键词 |
| M1 Schema & Anti-Hallucination | 100%（1/1） | 28.58 s | 通过结构校验，未编造百分比 |
| M4 Agent Tool Calling | 100%（1/1） | 5.46 s | 成功触发 `record_score` |

这些结果仅反映现有小规模测试用例，不代表大规模数据集上的表现。Agent 评测使用独立临时文件保存评分，不影响正式评分档案。

## API 一览

| 方法 | 路径 | 功能 |
| --- | --- | --- |
| GET | `/health` | 健康检查 |
| POST | `/api/analyze` | 简历与 JD 匹配诊断 |
| POST | `/api/interview/stream` | 轻量 SSE 流式模拟面试（仅 RAG 检索，不调工具） |
| POST | `/api/interview/agent` | Agent 模拟面试（非流式 JSON，保留用于自动化评测） |
| POST | `/api/interview/agent/stream` | Agent + SSE：实时推送工具轨迹、检索来源、评分和面试官回复 |
| GET | `/api/kb/docs` | 获取知识库文档列表 |
| POST | `/api/kb/docs` | 添加知识库文档 |
| GET | `/api/memory/scores` | 获取历史评分 |
| DELETE | `/api/memory/scores` | 清空历史评分 |

## Docker 部署

安装 Docker 并准备好 `backend/.env` 后，在项目根目录执行：

```bash
# 首次部署且评分文件不存在时创建；已有文件会保留
[ -f backend/memory_store.json ] || echo '[]' > backend/memory_store.json
docker compose up --build
```

打开 [http://localhost:5173](http://localhost:5173)。停止服务：

```bash
docker compose down
```

部署到远程服务器时，需要在构建前端前指定浏览器能够访问的后端地址：

```bash
VITE_API_BASE=https://your-api.example.com docker compose up --build
```

## 当前限制

- 知识库存于后端内存，重启后恢复为默认面经；评分档案会持久化到本地 JSON。
- 当前版本面向本地单用户使用，尚未提供登录和多用户隔离。公开部署前应增加鉴权并限制跨域来源。
- 如果当前 `backend/` 目录仍是独立的 Git 仓库，发布整个项目时请先确认要使用根目录仓库，并检查不要把任何密钥或个人评分数据提交上去。

## 简历项目描述（参考）

**OfferPilot｜AI 简历诊断与智能模拟面试平台**
技术栈：React、TypeScript、FastAPI、RAG、LLM Tool Calling、Docker

- 独立搭建前后端分离的 AI 求职平台，实现基于 Pydantic 的结构化简历诊断、附带原文依据的改写建议，以及可配置的模块化前端。
- 实现支持自动工具调用、引用溯源和摘要压缩的面试 Agent，通过 SSE 实时推送工具轨迹、评分和面试回复，并支持随时中止。
- 构建自动化评测脚本，在本地小样本测试中，RAG 检索 4/4 命中，简历结构化诊断和 Agent 评分工具调用均通过测试。

## 界面设计参考

- [Intervex](https://github.com/ibtesaamaslam/Intervex)：模拟面试工作区、评分环与表现概览。
- [Resume Matcher](https://github.com/srbhr/Resume-Matcher)：针对岗位 JD 编辑简历并审阅改写建议。
- [AI-Interviewer](https://github.com/vineet-777/AI-Interviewer)：React + TypeScript 模拟面试、即时反馈与历史记录。
