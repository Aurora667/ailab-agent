"""
AILab RAG - 知识库检索器。

功能：
1. 初始化 Milvus 和 Embedding 客户端
2. 用户查询向量化
3. Top K 向量相似度检索
4. 解析数据库返回结果
5. 返回结构化 RetrievedChunk 对象
"""

from .config import (
    RETRIEVAL_TOP_K,
    EMBEDDING_DIMENSION,
    DASHSCOPE_EMBEDDING_MODEL,
)

from .schemas import (
    DocumentChunk,
    RetrievedChunk,
)

from .function_03_embeddings import DashScopeEmbedding
from .function_04_vector_store import MilvusVectorStore


class KnowledgeRetriever:
    """AILab 企业知识库检索器。"""

    def __init__(self, multimodal: bool = False):

        # 初始化数据库客户端
        if multimodal:
            from ..multimodal.vector_store import MultimodalVectorStore
            from ..multimodal.embeddings import MultimodalEmbedding
            self.store = MultimodalVectorStore()
            embedding_class = MultimodalEmbedding
        else:
            self.store = MilvusVectorStore()
            embedding_class = DashScopeEmbedding

        try:
            # 检查已有知识库
            self.store.prepare_search()

            # 初始化 Embedding 客户端
            self.embedding = embedding_class()

        except Exception:
            self.store.close()
            raise

    # --------------------------------------------------
    # 1. 解析单条 Milvus 检索结果
    # --------------------------------------------------

    @staticmethod
    def parse_hit(
        hit: dict,
        rank: int,
        source: str = "dense",
        embedding_model: str = DASHSCOPE_EMBEDDING_MODEL,
    ) -> RetrievedChunk:
        entity = hit["entity"]

        # 检查文档向量与查询使用的模型是否一致
        if (
            entity["embedding_model"]
            != embedding_model
        ):
            raise RuntimeError(
                "Embedding model mismatch. "
                "Please rebuild the knowledge base."
            )

        # 从数据库记录恢复 DocumentChunk
        chunk = DocumentChunk(
            chunk_id=str(hit["chunk_id"]),
            doc_id=entity["doc_id"],
            title=entity["title"],
            version=entity["version"],
            file_name=entity["file_name"],
            source_sha256=entity["source_sha256"],
            section=entity["section"],
            start_line=int(entity["start_line"]),
            end_line=int(entity["end_line"]),
            text=entity["text"],
            content_type=entity.get("content_type", "text"),
            page=int(entity.get("page", 0)),
            asset_name=entity.get("asset_name", ""),
        )

        # COSINE 模式下，数值越大代表越相似
        score = float(hit["distance"])

        if source == "dense":

            return RetrievedChunk(
                chunk=chunk,
                score=score,
                rank=rank,
                dense_rank=rank,
            )

        if source == "bm25":

            return RetrievedChunk(
                chunk=chunk,
                score=score,
                rank=rank,
                bm25_score=score,
                bm25_rank=rank,
            )

        raise ValueError(
            f"Unknown retrieval source: {source}"
        )

    # --------------------------------------------------
    # 2. 执行知识库检索
    # --------------------------------------------------

    def retrieve(
        self,
        query: str,
        top_k: int = RETRIEVAL_TOP_K,
        *,
        content_type: str | None = None,
        query_vector: list[float] | None = None,
    ) -> list[RetrievedChunk]:
        """根据自然语言问题检索相关知识片段。"""

        query = query.strip()

        if not query:
            raise ValueError("Query cannot be empty.")

        if top_k <= 0:
            raise ValueError("top_k must be positive.")

        # Step 1：用户问题向量化
        if query_vector is None:
            query_vector = self.embedding.embed_query(query)

        # Step 2：检查向量维度
        if len(query_vector) != self.store.dimension:
            raise RuntimeError(
                "Query embedding dimension mismatch."
            )

        # Step 3：调用 Milvus 向量检索
        hits = self.store.search(
            query_vector=query_vector,
            top_k=top_k,
            content_type=content_type,
        )

        # Step 4：转换为统一的检索结果对象
        results = [
            self.parse_hit(
                hit,
                rank,
                source="dense",
                embedding_model=self.store.embedding_model,
            )
            for rank, hit in enumerate(
                hits,
                start=1,
            )
        ]

        return results

    # --------------------------------------------------
    # 3. 释放资源
    # --------------------------------------------------

    def close(self) -> None:

        try:
            self.embedding.close()

        finally:
            self.store.close()
