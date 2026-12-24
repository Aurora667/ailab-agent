"""
AILab RAG - 统一知识检索服务。

功能：
1. 接收自然语言查询
2. 调用 KnowledgeRetriever
3. 构造 Citation 引用证据
4. 为每次检索生成独立编号
5. 构造 LLM Context
6. 返回完整的 RAG 服务结果

不负责调用 LLM，不负责 Agent 调度。
"""

from dataclasses import dataclass
from time import perf_counter
from uuid import uuid4
import re

from .config import (
    RETRIEVAL_TOP_K,
    RERANK_ENABLED,
    RERANK_TOP_N,
)
from .function_07_reranker import (
    DashScopeReranker,
)
from .function_05_retriever import KnowledgeRetriever

from .function_06_citations import (
    build_citations,
    build_context,
)
from .config import (
    BM25_ENABLED,
    BM25_TOP_K,
    RRF_K,
    RRF_TOP_K,
)

from .function_08_bm25_retriever import (
    retrieve_bm25,
)

from .function_09_rrf_fusion import (
    rrf_fusion,
)

# --------------------------------------------------
# 1. RAG 服务返回的数据结构
# --------------------------------------------------

@dataclass(frozen=True)
class KnowledgeSearchResult:
    """一次完整知识库检索的返回结果。"""

    search_id: str

    query: str

    context: str

    citations: dict[str, dict]

    retrieval_ms: float


# --------------------------------------------------
# 2. 扩展 Citation ID
# --------------------------------------------------

def namespace_citations(
    citations: dict[str, dict],
    search_id: str,
) -> dict[str, dict]:
    """为不同检索批次的证据分配独立编号。"""

    namespaced = {}

    for index, evidence in enumerate(
        citations.values(),
        start=1,
    ):

        citation_id = f"S{search_id}_{index}"

        namespaced[citation_id] = {
            **evidence,
            "citation_id": citation_id,
        }

    return namespaced


# --------------------------------------------------
# 3. 统一知识检索服务
# --------------------------------------------------

def search_knowledge(
    query: str,
    top_k: int = RETRIEVAL_TOP_K,
    *,
    multimodal: bool = False,
) -> KnowledgeSearchResult:
    """执行知识检索并构造引用证据。"""

    query = query.strip()

    if not query:
        raise ValueError("Query cannot be empty.")

    if top_k <= 0:
        raise ValueError("top_k must be positive.")

    # 创建本次检索的独立标识
    search_id = uuid4().hex[:12]

    start_time = perf_counter()

    # --------------------------------------------------
    # Step 1：Dense Retrieval
    # --------------------------------------------------


    # --------------------------------------------------
    # Step 1：双路粗召回
    # --------------------------------------------------

    retriever = KnowledgeRetriever(multimodal=multimodal)
    visual_results = []

    try:

        # Dense Retrieval Top 5
        wants_figure = multimodal and bool(re.search(r"框架图|架构图|示意图|流程图|图例|图注|插图|图片|图[\s\d]|\b(?:figure|diagram|illustration|caption|image)\b", query, re.I))
        query_vector = retriever.embedding.embed_query(query) if wants_figure else None
        dense_results = retriever.retrieve(
            query=query,
            top_k=top_k,
            query_vector=query_vector,
        )
        if wants_figure:
            visual_results = retriever.retrieve(query, top_k, content_type="figure", query_vector=query_vector)

        # BM25 Retrieval Top 5
        if BM25_ENABLED:

            bm25_results = retrieve_bm25(
                store=retriever.store,
                query=query,
                top_k=BM25_TOP_K,
            )

        else:

            bm25_results = []

    finally:

        retriever.close()

    # --------------------------------------------------
    # Step 2：RRF 融合 Top 5
    # --------------------------------------------------

    if BM25_ENABLED:

        results = rrf_fusion(
            dense_results=dense_results,
            bm25_results=bm25_results,
            k=RRF_K,
            top_k=RRF_TOP_K,
        )

    else:

        results = dense_results

    if visual_results:
        existing_ids = {item.chunk.chunk_id for item in results}
        results = [*results, *(item for item in visual_results if item.chunk.chunk_id not in existing_ids)]

    # --------------------------------------------------
    # Step 3：Rerank 精排 Top 3
    # --------------------------------------------------

    if RERANK_ENABLED and results:

        reranker = DashScopeReranker()

        try:

            results = reranker.rerank(
                query=query,
                candidates=results,
                top_n=RERANK_TOP_N,
            )

        finally:

            reranker.close()

    # --------------------------------------------------
    # Step 4：构建 Citation
    # --------------------------------------------------

    citations = build_citations(results)

    # Step 4：扩展引用编号
    citations = namespace_citations(
        citations=citations,
        search_id=search_id,
    )

    # Step 5：构造 LLM Context
    context = build_context(citations)

    elapsed_ms = (
        perf_counter() - start_time
    ) * 1000

    # Step 6：返回统一服务对象
    return KnowledgeSearchResult(
        search_id=search_id,
        query=query,
        context=context,
        citations=citations,
        retrieval_ms=elapsed_ms,
    )
