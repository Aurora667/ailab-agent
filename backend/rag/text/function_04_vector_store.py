"""
AILab RAG - Milvus 向量数据库封装。

功能：
1. 初始化 Milvus 客户端
2. 创建 Collection Schema
3. 创建 FLAT 向量索引
4. 检查已有 Collection
5. 批量 Upsert
6. 查询数据数量
7. 向量相似度检索
"""

from dataclasses import asdict
from math import isfinite
from .config import (
    BM25_ENABLED,
    BM25_TOP_K,
    BM25_K1,
    BM25_B,
    BM25_SPARSE_FIELD,
    BM25_INDEX_NAME,
    BM25_ANALYZER_PARAMS,
    MILVUS_HYBRID_COLLECTION_NAME,
)
from pymilvus import (
    MilvusClient,
    DataType,
    Function,
    FunctionType,
)

from .config import (
    MILVUS_URI,
    MILVUS_COLLECTION_NAME,
    MILVUS_METRIC_TYPE,
    MILVUS_INDEX_TYPE,
    MILVUS_TIMEOUT,
    EMBEDDING_DIMENSION,
    DASHSCOPE_EMBEDDING_MODEL,
    RETRIEVAL_TOP_K,
)

from .schemas import DocumentChunk


# VARCHAR 字段及其最大 UTF-8 字节长度
VARCHAR_FIELDS = {
    "chunk_id": 128,
    "doc_id": 64,
    "title": 512,
    "version": 32,
    "file_name": 512,
    "source_sha256": 64,
    "section": 1024,
    "text": 16384,
    "embedding_text": 16384,
    "embedding_model": 128,
}


# 检索时需要返回的标量字段
OUTPUT_FIELDS = [
    *VARCHAR_FIELDS.keys(),
    "start_line",
    "end_line",
]


class MilvusVectorStore:
    """AILab 知识库向量数据库客户端。"""

    def __init__(
        self,
        bm25_enabled: bool = BM25_ENABLED,
    ):

        self.bm25_enabled = bm25_enabled

        self.collection_name = (
            MILVUS_HYBRID_COLLECTION_NAME
            if self.bm25_enabled
            else MILVUS_COLLECTION_NAME
        )

        self.dimension = EMBEDDING_DIMENSION

        self.metric_type = MILVUS_METRIC_TYPE

        self.index_type = MILVUS_INDEX_TYPE

        self.index_name = "embedding_index"
        self.embedding_model = DASHSCOPE_EMBEDDING_MODEL
        self.varchar_fields = dict(VARCHAR_FIELDS)
        self.location_fields = ["start_line", "end_line"]
        self.output_fields = [*self.varchar_fields, *self.location_fields]

        self.client = MilvusClient(
            uri=MILVUS_URI,
            timeout=MILVUS_TIMEOUT,
        )

    # --------------------------------------------------
    # 1. 创建 Collection Schema
    # --------------------------------------------------

    def _create_schema(self):

        schema = MilvusClient.create_schema(
            auto_id=False,
            enable_dynamic_field=False,
        )

        # --------------------------------------------------
        # 1. 添加原有 VARCHAR 字段
        # --------------------------------------------------

        for name, max_length in self.varchar_fields.items():

            field_params = {
                "field_name": name,
                "datatype": DataType.VARCHAR,
                "max_length": max_length,
                "is_primary": (name == "chunk_id"),
            }

            # BM25 使用标题 + 章节 + 正文作为检索文本
            if (
                self.bm25_enabled
                and name == "embedding_text"
            ):

                field_params.update({
                    "enable_analyzer": True,
                    "analyzer_params": (
                        BM25_ANALYZER_PARAMS
                    ),
                })

            schema.add_field(**field_params)

        # --------------------------------------------------
        # 2. 原文定位字段
        # --------------------------------------------------

        for field in self.location_fields:
            schema.add_field(field_name=field, datatype=DataType.INT64)

        # --------------------------------------------------
        # 3. Dense Vector
        # --------------------------------------------------

        schema.add_field(
            field_name="embedding",
            datatype=DataType.FLOAT_VECTOR,
            dim=self.dimension,
        )

        # --------------------------------------------------
        # 4. Sparse Vector + BM25 Function
        # --------------------------------------------------

        if self.bm25_enabled:

            schema.add_field(
                field_name=BM25_SPARSE_FIELD,
                datatype=DataType.SPARSE_FLOAT_VECTOR,
            )

            bm25_function = Function(
                name="ailab_bm25_function",
                input_field_names=[
                    "embedding_text"
                ],
                output_field_names=[
                    BM25_SPARSE_FIELD
                ],
                function_type=FunctionType.BM25,
            )

            schema.add_function(
                bm25_function
            )

        return schema

    # --------------------------------------------------
    # 2. 创建向量索引配置
    # --------------------------------------------------

    def _create_index_params(self):

        index_params = (
            self.client.prepare_index_params()
        )

        # --------------------------------------------------
        # 1. 原有 Dense Index
        # --------------------------------------------------

        index_params.add_index(
            field_name="embedding",
            index_name=self.index_name,
            index_type=self.index_type,
            metric_type=self.metric_type,
            params={},
        )

        # --------------------------------------------------
        # 2. BM25 Sparse Index
        # --------------------------------------------------

        if self.bm25_enabled:

            index_params.add_index(
                field_name=BM25_SPARSE_FIELD,
                index_name=BM25_INDEX_NAME,
                index_type="SPARSE_INVERTED_INDEX",
                metric_type="BM25",
                params={
                    "inverted_index_algo": (
                        "DAAT_MAXSCORE"
                    ),
                    "bm25_k1": BM25_K1,
                    "bm25_b": BM25_B,
                },
            )

        return index_params

    # --------------------------------------------------
    # 3. 检查已有 Collection 的基本结构
    # --------------------------------------------------

    def _validate_collection(self) -> None:

        info = self.client.describe_collection(
            collection_name=self.collection_name,
            timeout=MILVUS_TIMEOUT,
        )

        fields = {
            field["name"]: field
            for field in info["fields"]
        }

        expected_fields = set(
            self.output_fields + ["embedding"]
        )

        if self.bm25_enabled:

            expected_fields.add(
                BM25_SPARSE_FIELD
            )
        if set(fields) != expected_fields:

            raise RuntimeError(
                "Existing collection schema does not match "
                "the current RAG schema."
            )

        if info.get("auto_id"):
            raise RuntimeError(
                "Collection must use manual primary keys."
            )

        if not fields["chunk_id"].get("is_primary"):
            raise RuntimeError(
                "chunk_id must be the primary key."
            )

        # 检查向量维度
        actual_dimension = int(
            fields["embedding"]["params"]["dim"]
        )

        if actual_dimension != self.dimension:

            raise RuntimeError(
                "Collection dimension mismatch: "
                f"expected {self.dimension}, "
                f"got {actual_dimension}"
            )

        # 检查向量索引
        index_info = self.client.describe_index(
            collection_name=self.collection_name,
            index_name=self.index_name,
            timeout=MILVUS_TIMEOUT,
        )

        if index_info.get("index_type") != self.index_type:
            raise RuntimeError("Index type mismatch.")

        if index_info.get("metric_type") != self.metric_type:
            raise RuntimeError("Metric type mismatch.")
        # 检查 BM25 Index

        if self.bm25_enabled:

            sparse_index_info = (
                self.client.describe_index(
                    collection_name=self.collection_name,
                    index_name=BM25_INDEX_NAME,
                    timeout=MILVUS_TIMEOUT,
                )
            )

            if (
                sparse_index_info.get("index_type")
                != "SPARSE_INVERTED_INDEX"
            ):
                raise RuntimeError(
                    "Sparse index type mismatch."
                )

            if (
                sparse_index_info.get("metric_type")
                != "BM25"
            ):
                raise RuntimeError(
                    "Sparse metric type mismatch."
                )
    # --------------------------------------------------
    # 4. 确保 Collection 存在
    # --------------------------------------------------

    def ensure_collection(self) -> bool:
        """
        如果不存在则创建。

        返回：
        True  = 新建 Collection
        False = 使用已有 Collection
        """

        exists = self.client.has_collection(
            collection_name=self.collection_name,
            timeout=MILVUS_TIMEOUT,
        )

        if exists:

            self._validate_collection()

            self.client.load_collection(
                collection_name=self.collection_name,
                timeout=60,
            )

            return False

        schema = self._create_schema()

        index_params = self._create_index_params()

        self.client.create_collection(
            collection_name=self.collection_name,
            schema=schema,
            index_params=index_params,
            consistency_level="Strong",
            timeout=60,
        )

        self.client.load_collection(
            collection_name=self.collection_name,
            timeout=60,
        )

        return True
    # --------------------------------------------------
    # 准备已有 Collection，用于在线检索
    # --------------------------------------------------

    def prepare_search(self) -> None:
        """检查并加载已有知识库，不创建新的 Collection。"""

        exists = self.client.has_collection(
            collection_name=self.collection_name,
            timeout=MILVUS_TIMEOUT,
        )

        if not exists:
            raise RuntimeError(
                f"Collection {self.collection_name} does not exist. "
                "Please run: python -m rag.ingestion"
            )

        # 检查已有 Collection 的结构和索引
        self._validate_collection()

        # 加载 Collection，使其可以进行向量检索
        self.client.load_collection(
            collection_name=self.collection_name,
            timeout=60,
        )

        # 检查知识库是否为空
        if self.count() == 0:
            raise RuntimeError(
                "Knowledge base is empty. "
                "Please run: python -m rag.ingestion"
            )
    # --------------------------------------------------
    # 5. 验证向量
    # --------------------------------------------------

    def _validate_vector(
        self,
        vector: list[float],
    ) -> None:

        if len(vector) != self.dimension:

            raise ValueError(
                "Embedding dimension mismatch: "
                f"expected {self.dimension}, "
                f"got {len(vector)}"
            )

        if not all(isfinite(value) for value in vector):
            raise ValueError(
                "Embedding contains NaN or infinity."
            )

        if not any(value != 0 for value in vector):
            raise ValueError(
                "Embedding cannot be a zero vector."
            )

    # --------------------------------------------------
    # 6. 将 Chunk 转换成 Milvus Entity
    # --------------------------------------------------

    def _build_entity(
        self,
        chunk: DocumentChunk,
        vector: list[float],
    ) -> dict:

        self._validate_vector(vector)

        entity = {k: v for k, v in asdict(chunk).items() if k in self.output_fields}

        entity["embedding_text"] = chunk.embedding_text

        entity["embedding_model"] = (
            self.embedding_model
        )

        entity["embedding"] = vector

        # 检查字符串字段长度
        for name, max_length in self.varchar_fields.items():

            value = entity[name]

            if not isinstance(value, str):
                raise ValueError(
                    f"Invalid string field: {name}"
                )

            byte_length = len(
                value.encode("utf-8")
            )

            if byte_length > max_length:

                raise ValueError(
                    f"Field {name} exceeds max_length: "
                    f"{byte_length} > {max_length}"
                )

        return entity

    # --------------------------------------------------
    # 7. 批量写入向量
    # --------------------------------------------------

    def upsert_chunks(
        self,
        chunks: list[DocumentChunk],
        vectors: list[list[float]],
    ) -> int:

        if len(chunks) != len(vectors):

            raise ValueError(
                "Chunk count and vector count do not match."
            )

        if not chunks:
            return 0

        ids = [chunk.chunk_id for chunk in chunks]

        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate chunk IDs.")

        entities = [
            self._build_entity(chunk, vector)
            for chunk, vector in zip(chunks, vectors)
        ]

        result = self.client.upsert(
            collection_name=self.collection_name,
            data=entities,
            timeout=60,
        )

        return int(result["upsert_count"])

    # --------------------------------------------------
    # 8. 持久化数据
    # --------------------------------------------------

    def flush(self) -> None:

        self.client.flush(
            collection_name=self.collection_name,
            timeout=60,
        )

    # --------------------------------------------------
    # 9. 获取 Collection 数据数量
    # --------------------------------------------------

    def count(self) -> int:

        result = self.client.query(
            collection_name=self.collection_name,
            filter="",
            output_fields=["count(*)"],
            consistency_level="Strong",
            timeout=MILVUS_TIMEOUT,
        )

        return int(result[0]["count(*)"])

    # --------------------------------------------------
    # 10. 向量相似度检索
    # --------------------------------------------------

    def search(
        self,
        query_vector: list[float],
        top_k: int = RETRIEVAL_TOP_K,
        content_type: str | None = None,
    ) -> list[dict]:

        self._validate_vector(query_vector)

        if top_k <= 0:
            raise ValueError("top_k must be positive.")
        if content_type is not None and content_type not in {"text", "figure", "table", "formula"}:
            raise ValueError("Invalid content type")

        results = self.client.search(
            collection_name=self.collection_name,
            data=[query_vector],
            anns_field="embedding",
            limit=top_k,
            filter=f'content_type == "{content_type}"' if content_type else "",
            search_params={
                "metric_type": self.metric_type,
                "params": {},
            },
            output_fields=self.output_fields,
            consistency_level="Strong",
            timeout=MILVUS_TIMEOUT,
        )

        return results[0]
    
    def search_bm25(
        self,
        query: str,
        top_k: int = BM25_TOP_K,
    ) -> list[dict]:
        """执行 Milvus 原生 BM25 全文检索。"""

        if not self.bm25_enabled:
            raise RuntimeError(
                "BM25 is not enabled."
            )

        query = query.strip()

        if not query:
            raise ValueError(
                "Query cannot be empty."
            )

        if top_k <= 0:
            raise ValueError(
                "top_k must be positive."
            )

        results = self.client.search(
            collection_name=self.collection_name,

            # 直接传入原始文本
            data=[query],

            anns_field=BM25_SPARSE_FIELD,

            limit=top_k,

            search_params={
                "metric_type": "BM25",
                "params": {},
            },

            output_fields=self.output_fields,

            consistency_level="Strong",

            timeout=MILVUS_TIMEOUT,
        )

        return results[0]
    # --------------------------------------------------
    # 11. 获取 Collection 信息
    # --------------------------------------------------

    def describe(self) -> dict:

        return self.client.describe_collection(
            collection_name=self.collection_name,
            timeout=MILVUS_TIMEOUT,
        )

    # --------------------------------------------------
    # 12. 关闭客户端
    # --------------------------------------------------

    def close(self) -> None:

        self.client.close()
