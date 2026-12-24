"""Unified multimodal knowledge base settings."""

import os
import re

from ..text.config import DASHSCOPE_API_KEY, KNOWLEDGE_BASE_DIR


MULTIMODAL_EMBEDDING_MODEL = os.getenv("DASHSCOPE_MULTIMODAL_EMBEDDING_MODEL", "qwen3-vl-embedding")
MULTIMODAL_EMBEDDING_URL = os.getenv(
    "DASHSCOPE_MULTIMODAL_EMBEDDING_URL",
    "https://dashscope.aliyuncs.com/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding",
)
MULTIMODAL_EMBEDDING_DIMENSION = int(os.getenv("DASHSCOPE_MULTIMODAL_EMBEDDING_DIMENSION", "1024"))

PDF_DOCUMENTS_DIR = KNOWLEDGE_BASE_DIR / "pdf_documents"
MODEL_COLLECTION_PREFIX = (
    "ailab_knowledge_" + re.sub(r"[^a-zA-Z0-9_]", "_", MULTIMODAL_EMBEDDING_MODEL)
    + f"_{MULTIMODAL_EMBEDDING_DIMENSION}"
)
