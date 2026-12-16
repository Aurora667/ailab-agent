
"""
AILab RAG - Reciprocal Rank Fusion

负责：
1. 合并 Dense 和 BM25 检索结果
2. 根据 chunk_id 去重
3. 计算 RRF Score
4. 保留各阶段 Score 和 Rank
5. 返回融合后的 Top K
"""

from dataclasses import replace

from .config import (
    RRF_K,
    RRF_TOP_K,
)

from .schemas import RetrievedChunk


def rrf_fusion(
    dense_results: list[RetrievedChunk],
    bm25_results: list[RetrievedChunk],
    k: int = RRF_K,
    top_k: int = RRF_TOP_K,
) -> list[RetrievedChunk]:

    if k <= 0:
        raise ValueError(
            "RRF k must be positive."
        )

    if top_k <= 0:
        raise ValueError(
            "top_k must be positive."
        )

    # --------------------------------------------------
    # 1. 构造两路检索结果索引
    # --------------------------------------------------

    dense_map = {
        item.chunk.chunk_id: item
        for item in dense_results
    }

    bm25_map = {
        item.chunk.chunk_id: item
        for item in bm25_results
    }

    # --------------------------------------------------
    # 2. 合并并去重
    # --------------------------------------------------

    all_chunk_ids = (
        set(dense_map)
        | set(bm25_map)
    )

    candidates = []

    # --------------------------------------------------
    # 3. 计算 RRF Score
    # --------------------------------------------------

    for chunk_id in all_chunk_ids:

        dense = dense_map.get(chunk_id)

        bm25 = bm25_map.get(chunk_id)

        rrf_score = 0.0

        dense_rank = None

        bm25_rank = None

        bm25_score = None

        # Dense 排名贡献
        if dense is not None:

            dense_rank = dense.rank

            rrf_score += (
                1.0 / (k + dense_rank)
            )

        # BM25 排名贡献
        if bm25 is not None:

            bm25_rank = bm25.rank

            bm25_score = bm25.bm25_score

            rrf_score += (
                1.0 / (k + bm25_rank)
            )

        # 同一个 Chunk 的原文必须一致
        if (
            dense is not None
            and bm25 is not None
            and dense.chunk != bm25.chunk
        ):
            raise RuntimeError(
                f"Chunk metadata mismatch: {chunk_id}"
            )

        # 优先保留 Dense 对象；
        # 仅 BM25 召回时保留 BM25 对象
        original = (
            dense
            if dense is not None
            else bm25
        )

        assert original is not None

        fused = replace(
            original,
            dense_rank=dense_rank,
            bm25_rank=bm25_rank,
            bm25_score=bm25_score,
            rrf_score=rrf_score,
        )

        candidates.append(fused)

    # --------------------------------------------------
    # 4. 按 RRF Score 排序
    # --------------------------------------------------

    candidates.sort(
        key=lambda item: (
            -float(item.rrf_score),
            item.chunk.chunk_id,
        )
    )

    # --------------------------------------------------
    # 5. 保留 Top K，并重新分配融合排名
    # --------------------------------------------------

    results = [
        replace(
            item,
            rank=rank,
            rrf_rank=rank,
        )
        for rank, item in enumerate(
            candidates[:top_k],
            start=1,
        )
    ]

    return results