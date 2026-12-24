"""Model-specific collection using the existing Milvus retrieval pipeline."""

from ..text.config import BM25_ENABLED
from ..text.function_04_vector_store import MilvusVectorStore
from .config import MODEL_COLLECTION_PREFIX, MULTIMODAL_EMBEDDING_DIMENSION, MULTIMODAL_EMBEDDING_MODEL


class MultimodalVectorStore(MilvusVectorStore):
    def __init__(self, bm25_enabled: bool = BM25_ENABLED):
        super().__init__(bm25_enabled)
        self.collection_name = MODEL_COLLECTION_PREFIX + ("_hybrid" if bm25_enabled else "_dense")
        self.embedding_model = MULTIMODAL_EMBEDDING_MODEL
        self.dimension = MULTIMODAL_EMBEDDING_DIMENSION
        self.varchar_fields.update(content_type=20, asset_name=512)
        self.location_fields.append("page")
        self.output_fields = [*self.varchar_fields, *self.location_fields]
