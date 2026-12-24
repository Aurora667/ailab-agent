# AILab · 组学科研智能体

AILab 是一个面向组学科研场景的多智能体工作台。它把文献图文检索、数据文件处理和建模咨询放进同一条对话，用户可以查看引用原文、检查工具执行过程并下载生成产物。

项目源于我在生物信息学智能体平台实习期间积累的工程经验，是基于 LangChain、LangGraph、DeepAgents 和 Next.js 开发的个人重构项目。

## 界面预览 (｡•̀ᴗ-)✧

![AILab 组学科研工作台](docs/images/ailab-workspace.png)

*科研工作台提供文献检索、数据分析和建模任务的入口。*

![AILab 多模态检索结果，包含 PCA 图、图注和 PDF 引用](docs/images/ailab-rag-demo.png)

*多模态检索界面示例（合成数据）。回答中展示 PCA 图、图注和 PDF 引用。*

## 核心能力

| 能力 | 实现 |
| --- | --- |
| 多智能体编排 | Main Agent 将任务委派给 Knowledge、Modeling 或 Workspace Agent。子 Agent 使用独立上下文，支持程序化工具调用（PTC）、MCP 工具发现、Skills 渐进式披露和人工审批（HITL）。 |
| 多模态知识库 | MinerU 将 PDF 解析为正文、图片、表格和公式。Qwen3-VL-Embedding 将文字及图文内容编码到同一向量空间，Milvus 支持 Dense 和 BM25 召回，结合 RRF 与文本 Rerank 排序。回答可显示检索到的原图、图注、页码及 PDF 下载入口。 |
| 科研文件处理 | Workspace 支持 Docker Sandbox 和 Local Runtime，提供 Python 执行、文件处理与产物导出。使用 Docker 进行隔离，Local Runtime 面向可信的本机任务。 |
| 上下文与执行观测 | 支持工具参数截断、长工具结果卸载、上下文用量分类、PTC 执行展开及 Langfuse 调用链追踪。 |
| 错误反馈与恢复 | 捕获工具异常和进程退出码，向 Workspace Agent 回传错误日志以修复和限次重试。通过 LangGraph Checkpoint 与 SQLite 文件快照配对，恢复兼容断点上的消息和工作文件。 |

交互界面支持 DeepSeek API 和 OpenAI 兼容 vLLM 两种模型入口。当前训练工具演示平台审批与调度流程，Workspace 可以实际运行本机或容器中的 Python 代码。

## 本地启动

需要 Python 3.11、Node.js 22 和 pnpm。Docker 用于 Milvus 和容器执行环境。普通对话可以先使用 API 模式，之后再配置知识库与沙盒。

在**仓库的上一级目录**创建 `.env`。后端目前从该位置加载服务配置。使用自己的 API Key，并按供应商实际可用的模型名称填写配置。

```dotenv
DEEPSEEK_API_KEY=
DEEPSEEK_MODEL_NAME=deepseek-flash
```

在后端终端运行以下命令，安装依赖并启动 LangGraph 开发服务。

```powershell
cd backend
python -m pip install -r requirements-ptc.lock.txt
$env:PYTHONUTF8 = '1'
$env:AILAB_TOOL_CALLING_MODE = 'ptc'
$env:AILAB_PTC_ARTIFACTS = '1'
python -m langgraph_cli dev --no-browser --port 2025 --allow-blocking
```

在前端终端运行以下命令。

```powershell
cd frontend
pnpm install --frozen-lockfile
pnpm dev --port 3001
```

打开 [AILab 本地工作台](http://localhost:3001/?apiUrl=http%3A%2F%2F127.0.0.1%3A2025&assistantId=ailab_agent&chatHistoryOpen=true)。如果已设置 `NEXT_PUBLIC_API_URL`，前端优先使用该配置。`ailab_agent` 对应 API 模式，`ailab_agent_vllm` 对应 vLLM 模式。使用 vLLM 前需在 `.env` 配置 `VLLM_BASE_URL`、`VLLM_MODEL_NAME` 和 `VLLM_API_KEY`。

### 知识库与执行环境

- **多模态知识库**：使用 `docker compose -f infrastructure/milvus/docker-compose.yml up -d` 启动 Milvus，并配置 `DASHSCOPE_API_KEY`。启用 BM25 时设置 `BM25_ENABLED=true`。使用文本 Rerank 时配置 `DASHSCOPE_RERANK_URL`，或先设置 `RERANK_ENABLED=false`。PDF 解析与入库步骤见 [多模态 RAG 指南](backend/rag/multimodal/README.md)。
- **Docker Sandbox**：在仓库根目录执行 `docker build -t ailab-sandbox:1.0 infrastructure/sandbox`，然后在工作台选择 Docker Sandbox。
- **Langfuse**：使用已有的 Langfuse 服务时，在后端环境配置服务地址与项目凭据。

## 检索评测

独立的文本检索基准覆盖 5 类语料和 472 个问题。在该实验中，答案字符区间召回率从 Dense 的 **92.61%** 提升至混合召回后精排的 **96.94%**。索引对比中，HNSW 在相同答案召回率下将批量吞吐量从约 **2,004 QPS** 提升到 **2,892 QPS**。这些数值对应各自的文本基准设置，多模态 PDF 检索采用独立验证。 [RAG Benchmark 报告](https://github.com/Aurora667/rag-retrieval-benchmark/blob/main/docs/BENCHMARK_REPORT.md)

## 代码目录

| 路径 | 职责 |
| --- | --- |
| `backend/agents/` | Agent 编排、任务分发与工具接入 |
| `backend/rag/` | 文档解析、入库、检索及引用构建 |
| `backend/services/` | 执行追踪、任务生命周期与断点恢复 |
| `backend/sandbox_manager/` | Docker 和本机执行后端 |
| `frontend/` | 聊天工作台、图文引用、插件及执行过程展示 |
| `infrastructure/` | Milvus Compose 与沙盒镜像定义 |

项目采用 [MIT 许可证](LICENSE)。前端基于 [Agent Chat UI](https://github.com/langchain-ai/agent-chat-ui) 改造，并保留了[上游许可证](frontend/LICENSE)。
