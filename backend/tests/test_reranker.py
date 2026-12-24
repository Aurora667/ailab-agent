
"""
AILab RAG - Reranker 测试

对比 Dense Retrieval 与 Rerank 结果。
"""

from rag.text.function_05_retriever import (
    KnowledgeRetriever,
)

from rag.text.function_07_reranker import (
    DashScopeReranker,
)


def main():

    query = (
        "分类任务如何划分训练集和测试集，"
        "以及如何保证实验可复现？"
    )

    print("=" * 70)

    print("AILab Reranker Test")

    print("=" * 70)

    print(f"\nQuery: {query}")

    # --------------------------------------------------
    # 1. 执行 Dense Retrieval
    # --------------------------------------------------

    retriever = KnowledgeRetriever()

    try:

        candidates = retriever.retrieve(
            query=query,
            top_k=5,
        )

    finally:

        retriever.close()

    print("\n[1] Dense Retrieval Results")

    for item in candidates:

        print(
            f"\nRank: {item.rank}"
            f" | Score: {item.score:.4f}"
        )

        print(f"Chunk: {item.chunk.chunk_id}")

        print(f"Section: {item.chunk.section}")

        print(f"Text: {item.chunk.text}")

    # --------------------------------------------------
    # 2. 执行 Rerank
    # --------------------------------------------------

    reranker = DashScopeReranker()

    try:

        results = reranker.rerank(
            query=query,
            candidates=candidates,
            top_n=3,
        )

    finally:

        reranker.close()

    print("\n" + "=" * 70)

    print("\n[2] Rerank Results")

    for item in results:

        print(
            f"\nFinal Rank: {item.rank}"
            f" | Dense Rank: {item.dense_rank}"
        )

        print(
            f"Dense Score: {item.score:.4f}"
            f" | Rerank Score: "
            f"{item.rerank_score:.4f}"
        )

        print(f"Chunk: {item.chunk.chunk_id}")

        print(f"Section: {item.chunk.section}")

        print(f"Text: {item.chunk.text}")

    # --------------------------------------------------
    # 3. 验证结果
    # --------------------------------------------------

    original_map = {
        item.chunk.chunk_id: item
        for item in candidates
    }

    assert len(candidates) == 5

    assert len(results) == 3

    assert [item.rank for item in results] == [
        1, 2, 3
    ]

    assert len({
        item.chunk.chunk_id
        for item in results
    }) == 3

    for item in results:

        original = original_map[
            item.chunk.chunk_id
        ]

        assert item.chunk == original.chunk

        assert item.score == original.score

        assert item.dense_rank == original.rank

        assert item.rerank_score is not None

    scores = [
        item.rerank_score
        for item in results
    ]

    assert scores == sorted(
        scores,
        reverse=True,
    )

    print("\n" + "=" * 70)

    print("Dense Retrieval: PASS")

    print("Rerank Top 3: PASS")

    print("Metadata Preservation: PASS")

    print("Rank Validation: PASS")


if __name__ == "__main__":

    main()