
"""
AILab Hybrid Retrieval Test

Dense Top 5
BM25 Top 5
RRF Top 5
Rerank Top 3
"""

from math import isclose

from rag.text.config import (
    BM25_ENABLED,
    RRF_K,
    RRF_TOP_K,
)

from rag.text.function_05_retriever import (
    KnowledgeRetriever,
)

from rag.text.function_07_reranker import (
    DashScopeReranker,
)

from rag.text.function_08_bm25_retriever import (
    retrieve_bm25,
)

from rag.text.function_09_rrf_fusion import (
    rrf_fusion,
)


def print_results(title, results):

    print("\n" + "=" * 70)

    print(title)

    print("Count:", len(results))

    for item in results:

        print(
            f"\nRank: {item.rank}"
            f" | Chunk: {item.chunk.chunk_id}"
        )

        print(
            f"Dense Rank: {item.dense_rank}"
            f" | Score: {item.dense_score}"
        )

        print(
            f"BM25 Rank: {item.bm25_rank}"
            f" | Score: {item.bm25_score}"
        )

        print(
            f"RRF Rank: {item.rrf_rank}"
            f" | Score: {item.rrf_score}"
        )

        print(
            f"Rerank Score: "
            f"{item.rerank_score}"
        )

        print(
            f"Section: {item.chunk.section}"
        )

        print(
            f"Text: {item.chunk.text}"
        )


def main():

    assert BM25_ENABLED, (
        "Set BM25_ENABLED=true first."
    )

    query = (
        "分类任务如何划分训练集和测试集，"
        "以及如何保证实验可复现？"
    )

    print("Query:", query)

    # --------------------------------------------------
    # Stage 1：双路召回
    # --------------------------------------------------

    retriever = KnowledgeRetriever()

    try:

        print(
            "Collection:",
            retriever.store.collection_name,
        )

        dense_results = retriever.retrieve(
            query=query,
            top_k=5,
        )

        bm25_results = retrieve_bm25(
            store=retriever.store,
            query=query,
            top_k=5,
        )

    finally:

        retriever.close()

    print_results(
        "[1] Dense Retrieval",
        dense_results,
    )

    print_results(
        "[2] BM25 Retrieval",
        bm25_results,
    )

    # --------------------------------------------------
    # Stage 2：RRF Fusion
    # --------------------------------------------------

    fused_results = rrf_fusion(
        dense_results=dense_results,
        bm25_results=bm25_results,
        k=RRF_K,
        top_k=RRF_TOP_K,
    )

    print_results(
        "[3] RRF Fusion",
        fused_results,
    )

    # --------------------------------------------------
    # Stage 3：Reranker
    # --------------------------------------------------

    reranker = DashScopeReranker()

    try:

        final_results = reranker.rerank(
            query=query,
            candidates=fused_results,
            top_n=3,
        )

    finally:

        reranker.close()

    print_results(
        "[4] Rerank Top 3",
        final_results,
    )

    # --------------------------------------------------
    # Stage 4：完整校验
    # --------------------------------------------------

    dense_ids = {
        x.chunk.chunk_id
        for x in dense_results
    }

    bm25_ids = {
        x.chunk.chunk_id
        for x in bm25_results
    }

    union_ids = dense_ids | bm25_ids

    overlap_ids = dense_ids & bm25_ids

    fused_ids = {
        x.chunk.chunk_id
        for x in fused_results
    }

    final_ids = {
        x.chunk.chunk_id
        for x in final_results
    }

    assert 0 < len(dense_results) <= 5

    assert 0 < len(bm25_results) <= 5

    assert len(fused_results) == min(
        len(union_ids),
        RRF_TOP_K,
    )

    assert len(final_results) == min(
        len(fused_results),
        3,
    )

    assert len(fused_ids) == len(
        fused_results
    )

    assert len(final_ids) == len(
        final_results
    )

    assert final_ids <= fused_ids

    # 验证 RRF 数学公式
    for item in fused_results:

        expected_score = 0.0

        if item.dense_rank is not None:

            expected_score += 1 / (
                RRF_K + item.dense_rank
            )

        if item.bm25_rank is not None:

            expected_score += 1 / (
                RRF_K + item.bm25_rank
            )

        assert isclose(
            item.rrf_score,
            expected_score,
        )

    # 验证 Rerank 后原始 Metadata 不丢失
    fused_map = {
        item.chunk.chunk_id: item
        for item in fused_results
    }

    for item in final_results:

        original = fused_map[
            item.chunk.chunk_id
        ]

        assert item.chunk == original.chunk

        assert (
            item.dense_rank
            == original.dense_rank
        )

        assert (
            item.bm25_rank
            == original.bm25_rank
        )

        assert (
            item.rrf_rank
            == original.rrf_rank
        )

        assert item.rerank_score is not None

    assert [
        item.rank
        for item in final_results
    ] == list(
        range(1, len(final_results) + 1)
    )

    assert [
        x.rerank_score
        for x in final_results
    ] == sorted(
        [
            x.rerank_score
            for x in final_results
        ],
        reverse=True,
    )

    print("\n" + "=" * 70)

    print("[5] Summary")

    print("Dense Count:", len(dense_ids))

    print("BM25 Count:", len(bm25_ids))

    print("Overlap Count:", len(overlap_ids))

    print("Unique Count:", len(union_ids))

    print("RRF Count:", len(fused_results))

    print("Rerank Count:", len(final_results))

    print(
        "BM25 Only Chunks:",
        sorted(bm25_ids - dense_ids),
    )

    print("\nDense Retrieval: PASS")

    print("BM25 Retrieval: PASS")

    print("RRF Fusion: PASS")

    print("Rerank: PASS")

    print("Metadata Preservation: PASS")


if __name__ == "__main__":

    main()