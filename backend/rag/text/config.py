
"""
AILab RAG 配置管理模块。

负责：
1. 项目路径管理
2. DashScope Embedding 配置
3. Milvus 数据库配置
4. 文档切分与检索参数
"""

import os
from pathlib import Path

from dotenv import load_dotenv


# ==================================================
# 1. 项目路径配置
# ==================================================

RAG_DIR = Path(__file__).resolve().parent

BACKEND_DIR = RAG_DIR.parent.parent

PROJECT_DIR = BACKEND_DIR.parent

WORKSPACE_DIR = PROJECT_DIR.parent


# ==================================================
# 2. 环境变量加载
# ==================================================

ENV_FILE = WORKSPACE_DIR / ".env"

load_dotenv(dotenv_path=ENV_FILE)


# ==================================================
# 3. 知识库路径配置
# ==================================================

KNOWLEDGE_BASE_DIR = PROJECT_DIR / "knowledge_base"

DOCUMENTS_DIR = KNOWLEDGE_BASE_DIR / "documents"

CHUNKS_DIR = KNOWLEDGE_BASE_DIR / "chunks"

MANIFESTS_DIR = KNOWLEDGE_BASE_DIR / "manifests"


# ==================================================
# 4. DashScope Embedding 配置
# ==================================================

DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY")

DASHSCOPE_BASE_URL = os.getenv("DASHSCOPE_BASE_URL")

DASHSCOPE_EMBEDDING_MODEL = os.getenv(
    "DASHSCOPE_EMBEDDING_MODEL"
)

EMBEDDING_BATCH_SIZE = 10

EMBEDDING_TIMEOUT = 60.0


# ==================================================
# 5. Milvus 配置
# ==================================================

MILVUS_URI = os.getenv(
    "MILVUS_URI",
    "http://127.0.0.1:19530"
)

MILVUS_COLLECTION_NAME = "ailab_knowledge_base"

MILVUS_METRIC_TYPE = "COSINE"

MILVUS_TIMEOUT = 10.0


# ==================================================
# 6. 文档切分配置
# ==================================================

CHUNK_SIZE = 500

CHUNK_OVERLAP = 80


# ==================================================
# 7. 检索配置
# ==================================================

RETRIEVAL_TOP_K = 5
# ==================================================
# 8. Rerank 配置
# ==================================================

RERANK_ENABLED = (
    os.getenv("RERANK_ENABLED", "true")
    .strip()
    .lower()
    == "true"
)

DASHSCOPE_RERANK_MODEL = os.getenv(
    "DASHSCOPE_RERANK_MODEL",
    "qwen3.7-text-rerank",
)

DASHSCOPE_RERANK_URL = os.getenv(
    "DASHSCOPE_RERANK_URL"
)

RERANK_TOP_N = 3

RERANK_TIMEOUT = 30.0

RERANK_INSTRUCT = (
    "Given a technical question, retrieve "
    "relevant passages that directly answer "
    "the question."
)
# ==================================================
# BM25 混合检索配置
# ==================================================

BM25_ENABLED = (
    os.getenv("BM25_ENABLED", "false")
    .strip()
    .lower()
    == "true"
)

# 保留原有 Dense Collection
MILVUS_HYBRID_COLLECTION_NAME = (
    "ailab_knowledge_base_hybrid"
)

BM25_TOP_K = 5

BM25_K1 = 1.2

BM25_B = 0.75

BM25_SPARSE_FIELD = "sparse_embedding"

BM25_INDEX_NAME = "sparse_embedding_index"

# 中文分词 + 英文小写转换 + 去除独立标点
BM25_ANALYZER_PARAMS = {
    "tokenizer": "jieba",
    "filter": [
        "lowercase",
        "removepunct",
    ],
}


# ==================================================
# RRF 融合配置
# ==================================================

RRF_K = 60

RRF_TOP_K = 5
# ==================================================
# 8. 配置校验
# ==================================================

def validate_embedding_config() -> None:
    """检查 Embedding API 所需配置是否完整。"""

    required_configs = {
        "DASHSCOPE_API_KEY": DASHSCOPE_API_KEY,
        "DASHSCOPE_BASE_URL": DASHSCOPE_BASE_URL,
        "DASHSCOPE_EMBEDDING_MODEL": DASHSCOPE_EMBEDDING_MODEL,
    }

    missing = [
        name
        for name, value in required_configs.items()
        if not value or not value.strip()
    ]

    if missing:
        raise ValueError(
            f"Missing embedding configurations: {missing}. "
            f"Please check {ENV_FILE}"
        )

# ==================================================
# 9. 向量维度与索引配置
# ==================================================

EMBEDDING_DIMENSION = 1024

MILVUS_INDEX_TYPE = "FLAT"
