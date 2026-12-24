
"""
AILab RAG - DashScope Embedding Client

提供：
1. 单条查询文本向量化
2. 多条文档文本批量向量化
3. 自动分批请求
4. 向量维度一致性检查
"""

from openai import OpenAI

from .config import (
    DASHSCOPE_API_KEY,
    DASHSCOPE_BASE_URL,
    DASHSCOPE_EMBEDDING_MODEL,
    EMBEDDING_BATCH_SIZE,
    EMBEDDING_TIMEOUT,
    validate_embedding_config,
)


class DashScopeEmbedding:
    """基于 OpenAI 兼容接口的 DashScope 向量化客户端。"""

    def __init__(self):
        # 校验环境变量
        validate_embedding_config()

        self.model = DASHSCOPE_EMBEDDING_MODEL

        self.batch_size = EMBEDDING_BATCH_SIZE

        # 首次请求后确定实际向量维度
        self.dimension: int | None = None

        # 初始化 OpenAI 兼容客户端
        self.client = OpenAI(
            api_key=DASHSCOPE_API_KEY,
            base_url=DASHSCOPE_BASE_URL,
            timeout=EMBEDDING_TIMEOUT,
            max_retries=2,
        )

    def _embed_batch(
        self,
        texts: list[str]
    ) -> list[list[float]]:
        """执行单批次 Embedding API 请求。"""

        if not texts:
            return []

        if any(not text.strip() for text in texts):
            raise ValueError(
                "Embedding input cannot contain empty text."
            )

        response = self.client.embeddings.create(
            model=self.model,
            input=texts,
            encoding_format="float",
        )

        # 根据 index 恢复原始输入顺序
        items = sorted(
            response.data,
            key=lambda item: item.index
        )

        if [item.index for item in items] != list(
            range(len(texts))
        ):
            raise RuntimeError(
                "Invalid embedding response indices."
            )

        vectors = [
            item.embedding
            for item in items
        ]

        # 检查并记录向量维度
        for vector in vectors:

            current_dimension = len(vector)

            if current_dimension == 0:
                raise RuntimeError(
                    "Received an empty embedding vector."
                )

            if self.dimension is None:
                self.dimension = current_dimension

            elif current_dimension != self.dimension:
                raise RuntimeError(
                    "Embedding dimension mismatch: "
                    f"expected {self.dimension}, "
                    f"got {current_dimension}"
                )

        return vectors

    def embed_documents(
        self,
        texts: list[str]
    ) -> list[list[float]]:
        """将多条文档文本转换为向量，自动分批请求。"""

        all_vectors = []

        for start in range(
            0,
            len(texts),
            self.batch_size
        ):
            batch = texts[
                start:start + self.batch_size
            ]

            batch_vectors = self._embed_batch(batch)

            all_vectors.extend(batch_vectors)

        return all_vectors

    def embed_query(
        self,
        text: str
    ) -> list[float]:
        """将单条用户查询转换为向量。"""

        vectors = self._embed_batch([text])

        return vectors[0]

    def close(self) -> None:
        """释放 HTTP 客户端连接资源。"""

        self.client.close()