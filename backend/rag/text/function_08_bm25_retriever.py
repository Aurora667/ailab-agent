"""
AILab RAG - BM25 Retriever

负责：
1. 接收自然语言查询
2. 调用 Milvus BM25 Search
3. 恢复 DocumentChunk 和 Metadata
4. 返回带有 BM25 Score 和 Rank 的结果

不调用 Embedding API。
"""

from .config import BM25_TOP_K

from .schemas import RetrievedChunk

from .function_04_vector_store import (
    MilvusVectorStore,
)

from .function_05_retriever import (
    KnowledgeRetriever,
)


def retrieve_bm25(
    store: MilvusVectorStore,
    query: str,
    top_k: int = BM25_TOP_K,
) -> list[RetrievedChunk]:

    hits = store.search_bm25(
        query=query,
        top_k=top_k,
    )

    results = [
        KnowledgeRetriever.parse_hit(
            hit,
            rank,
            source="bm25",
            embedding_model=store.embedding_model,
        )
        for rank, hit in enumerate(
            hits,
            start=1,
        )
    ]

    return results
