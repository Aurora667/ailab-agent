
"""
AILab RAG - DashScope Reranker

功能：
1. 接收 Query 和候选 RetrievedChunk
2. 调用 DashScope Rerank API
3. 根据返回的 index 恢复原始 Chunk
4. 保存原始召回分数与重排序分数
5. 返回最终 Top N

不执行数据库查询，不生成 Citation。
"""

import math

import httpx

from dataclasses import replace

from .config import (
    DASHSCOPE_API_KEY,
    DASHSCOPE_RERANK_MODEL,
    DASHSCOPE_RERANK_URL,
    RERANK_TOP_N,
    RERANK_TIMEOUT,
    RERANK_INSTRUCT,
)

from .schemas import RetrievedChunk


class DashScopeReranker:
    """DashScope 文本重排序客户端。"""

    def __init__(self):

        if not DASHSCOPE_API_KEY:
            raise ValueError(
                "Missing DASHSCOPE_API_KEY."
            )

        if not DASHSCOPE_RERANK_URL:
            raise ValueError(
                "Missing DASHSCOPE_RERANK_URL."
            )

        self.model = DASHSCOPE_RERANK_MODEL

        self.url = DASHSCOPE_RERANK_URL

        self.client = httpx.Client(
            timeout=RERANK_TIMEOUT,
            headers={
                "Authorization": (
                    f"Bearer {DASHSCOPE_API_KEY}"
                ),
                "Content-Type": "application/json",
            },
        )

    # --------------------------------------------------
    # 1. 执行重排序
    # --------------------------------------------------

    def rerank(
        self,
        query: str,
        candidates: list[RetrievedChunk],
        top_n: int = RERANK_TOP_N,
    ) -> list[RetrievedChunk]:

        query = query.strip()

        if not query:
            raise ValueError("Query cannot be empty.")

        if top_n <= 0:
            raise ValueError("top_n must be positive.")

        if not candidates:
            return []

        # 防止候选数量小于 top_n
        top_n = min(top_n, len(candidates))

        # 使用标题、章节路径和正文
        documents = [
            item.chunk.embedding_text
            for item in candidates
        ]

        # 构造 DashScope 原生 HTTP 请求
        payload = {
            "model": self.model,
            "input": {
                "query": query,
                "documents": documents,
            },
            "parameters": {
                "top_n": top_n,
                "return_documents": False,
                "instruct": RERANK_INSTRUCT,
            },
        }

        # 调用重排序 API
        response = self.client.post(
            self.url,
            json=payload,
        )

        response.raise_for_status()

        data = response.json()

        # 检查 API 业务错误
        if data.get("code"):
            raise RuntimeError(
                f"Rerank API error: "
                f"{data.get('code')} - "
                f"{data.get('message')}"
            )

        # 获取排序结果
        ranked_items = data.get(
            "output", {}
        ).get("results")

        if not isinstance(ranked_items, list):
            raise RuntimeError(
                "Invalid rerank response."
            )

        if len(ranked_items) != top_n:
            raise RuntimeError(
                "Unexpected rerank result count."
            )

        # --------------------------------------------------
        # 2. 恢复原始 RetrievedChunk
        # --------------------------------------------------

        results = []

        seen_indices = set()

        for final_rank, item in enumerate(
            ranked_items,
            start=1,
        ):

            index = item["index"]

            rerank_score = float(
                item["relevance_score"]
            )

            # 检查 index 合法性
            if (
                type(index) is not int
                or not 0 <= index < len(candidates)
            ):
                raise RuntimeError(
                    f"Invalid rerank index: {index}"
                )

            if index in seen_indices:
                raise RuntimeError(
                    f"Duplicate rerank index: {index}"
                )

            seen_indices.add(index)

            # 检查重排序分数
            if (
                not math.isfinite(rerank_score)
                or not 0.0 <= rerank_score <= 1.0
            ):
                raise RuntimeError(
                    "Invalid rerank score."
                )

            original = candidates[index]

            # 保留原始 Chunk 和 Dense Score
            reranked = replace(
                original,
                rank=final_rank,
                rerank_score=rerank_score,
            )

            results.append(reranked)

        return results

    # --------------------------------------------------
    # 3. 释放 HTTP 客户端
    # --------------------------------------------------

    def close(self) -> None:

        self.client.close()