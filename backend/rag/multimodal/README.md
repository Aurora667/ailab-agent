# PDF 多模态 RAG 实验

MinerU 从 PDF 输出 `*_content_list.json`，本模块读取其中的块类型、页码、坐标、图注、图片路径、表格 HTML 和公式 LaTeX，生成可预览的 `chunks.json`。

| 内容 | Chunk | Embedding |
| --- | --- | --- |
| 正文、标题 | 文本块和章节信息 | 多模态模型的纯文本输入 |
| 图片 | 图片 + 图注 + 图下注释 | `DASHSCOPE_MULTIMODAL_EMBEDDING_MODEL`，融合模式 |
| 表格 | 表题、单元格文本、原始 HTML、原图 | 多模态模型的图文融合输入 |
| 公式 | LaTeX、原图 | 多模态模型的图文融合输入 |

正文、图片、表格、公式以及原有 Markdown 均使用 `qwen3-vl-embedding` 生成向量。查询复用原有 Dense + BM25、RRF 和 Rerank 流程；查找图片时增加同一索引内的图片类型召回。

## 运行

在 `backend` 目录和 `langchain_ptc` 环境中运行。当前 Windows 实验使用 MinerU 发行标签 `mineru-2.7.6-released`，安装在 `rag/multimodal/output/mineru-venv` 独立环境中。首次解析会下载本地模型权重。

重新搭建实验环境时，在 `backend` 目录运行以下命令。

```powershell
git clone --depth 1 --branch mineru-2.7.6-released https://github.com/opendatalab/MinerU.git rag/multimodal/output/MinerU
uv venv rag/multimodal/output/mineru-venv --python 3.11
uv pip install --python rag/multimodal/output/mineru-venv/Scripts/python.exe './rag/multimodal/output/MinerU[pipeline]' six 'torch==2.8.0' 'torchvision==0.23.0'
```

```powershell
python -m rag.multimodal.parse_pdf 'path/to/paper.pdf'
```

解析并向量化时增加 `--embed` 参数。可以通过 `--content-list <文件>` 导入已完成的 MinerU JSON，避免重复运行模型。

```powershell
python -m rag.multimodal.parse_pdf 'path/to/paper.pdf' --embed
```

生成文件位于 `output/<PDF文件名>_mineru/`，包括 `index.html`、`chunks.json`、`assets/`、`pages/`、MinerU 原始输出目录及向量化生成的 `embeddings.json`。

## 知识库入库

统一入库入口会先读取仓库根目录 `knowledge_base/documents/` 下的 Markdown。首次运行请至少放入一份你有权使用的文档。下面是一份可保存为 `knowledge_base/documents/sample.md` 的格式示例。

```markdown
---
doc_id: SAMPLE-001
title: 示例文档
version: "1"
department: Research
status: draft
classification: public
effective_date: "2026-01-01"
---

# 文档说明

这是一份用于验证知识库入库和检索的示例文档。
```

在 `backend/` 下执行入库命令。仅有 Markdown 时可以省略两个参数。

```powershell
python -m rag.ingestion --pdf 'path/to/paper.pdf' --manifest 'rag/multimodal/output/paper_mineru/chunks.json'
```

入库会注册 PDF 原件、Chunk 和图像到 `knowledge_base/pdf_documents/`，并将现有 Markdown 与 PDF 内容一并向量化到按模型及维度命名的 Milvus Collection。当前启用 BM25 时，默认集合为 `ailab_knowledge_qwen3_vl_embedding_1024_hybrid`。不带参数执行 `python -m rag.ingestion` 可以重新构建当前注册文档的向量。

## DashScope 配置

从仓库上一级的 `.env` 读取 `DASHSCOPE_API_KEY`。以下多模态配置有默认值，可以按需写入同一个 `.env`。

```dotenv
DASHSCOPE_MULTIMODAL_EMBEDDING_MODEL=qwen3-vl-embedding
DASHSCOPE_MULTIMODAL_EMBEDDING_DIMENSION=1024
DASHSCOPE_MULTIMODAL_EMBEDDING_URL=https://dashscope.aliyuncs.com/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding
```

图文融合请求通过 DashScope 原生 REST 接口发送，模型参数 `enable_fusion=true`，每个图文 Chunk 获得一个向量。
