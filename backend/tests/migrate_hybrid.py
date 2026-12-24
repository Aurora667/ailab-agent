
"""
AILab RAG - Hybrid Collection Migration

从原有 Dense Collection 迁移：

1. 原始 Chunk
2. Metadata
3. 已经生成的 Dense Vector

由 Milvus 自动生成 BM25 Sparse Vector。

不调用 Embedding API。
不删除原有 Collection。
"""

from rag.text.config import (
    BM25_ANALYZER_PARAMS,
    DASHSCOPE_EMBEDDING_MODEL,
)

from rag.text.function_04_vector_store import (
    MilvusVectorStore,
    OUTPUT_FIELDS,
)


def main():

    source = MilvusVectorStore(
        bm25_enabled=False,
    )

    target = None

    try:

        target = MilvusVectorStore(
            bm25_enabled=True,
        )

        print("=" * 60)
        print("AILab Hybrid Collection Migration")
        print("=" * 60)

        print(
            "Source:",
            source.collection_name,
        )

        print(
            "Target:",
            target.collection_name,
        )

        # --------------------------------------------------
        # 1. 检查原有知识库
        # --------------------------------------------------

        source.prepare_search()

        source_count = source.count()

        print(
            "\nSource Count:",
            source_count,
        )

        # 当前小规模知识库使用一次性 Query
        if not 0 < source_count <= 10000:

            raise RuntimeError(
                "Use a paginated migration "
                "for larger collections."
            )

        # --------------------------------------------------
        # 2. 测试中文分词
        # --------------------------------------------------

        tokens = source.client.run_analyzer(
            "SVM 分类任务 random_state max_depth 分层抽样",
            BM25_ANALYZER_PARAMS,
        )

        print("\nAnalyzer Test:")
        print(tokens)

        # --------------------------------------------------
        # 3. 读取全部原始数据和 Dense Vector
        # --------------------------------------------------

        rows = source.client.query(
            collection_name=source.collection_name,
            filter="",
            output_fields=[
                *OUTPUT_FIELDS,
                "embedding",
            ],
            limit=source_count,
            consistency_level="Strong",
            timeout=60,
        )

        if len(rows) != source_count:

            raise RuntimeError(
                "Source row count mismatch."
            )

        source_ids = {
            row["chunk_id"]
            for row in rows
        }

        if len(source_ids) != source_count:

            raise RuntimeError(
                "Duplicate source chunk IDs."
            )

        for row in rows:

            if (
                row["embedding_model"]
                != DASHSCOPE_EMBEDDING_MODEL
            ):
                raise RuntimeError(
                    "Embedding model mismatch."
                )

            if (
                len(row["embedding"])
                != target.dimension
            ):
                raise RuntimeError(
                    "Embedding dimension mismatch."
                )

        # --------------------------------------------------
        # 4. 创建 Hybrid Collection
        # --------------------------------------------------

        created = target.ensure_collection()

        print(
            "\nHybrid Collection Created:",
            created,
        )

        # 如果已有数据，避免意外覆盖其他实验
        if target.count() != 0:

            raise RuntimeError(
                "Target collection is not empty. "
                "Migration stopped for safety."
            )

        # --------------------------------------------------
        # 5. 写入现有数据
        # --------------------------------------------------

        # 不传 sparse_embedding
        # Milvus BM25 Function 自动生成

        result = target.client.insert(
            collection_name=target.collection_name,
            data=rows,
            timeout=60,
        )

        print(
            "Insert Result:",
            result,
        )

        target.flush()

        # --------------------------------------------------
        # 6. 校验迁移结果
        # --------------------------------------------------

        target_count = target.count()

        target_rows = target.client.query(
            collection_name=target.collection_name,
            filter="",
            output_fields=["chunk_id"],
            limit=source_count,
            consistency_level="Strong",
            timeout=60,
        )

        target_ids = {
            row["chunk_id"]
            for row in target_rows
        }

        assert target_count == source_count

        assert target_ids == source_ids

        print(
            "\nSource Count:",
            source_count,
        )

        print(
            "Target Count:",
            target_count,
        )

        print(
            "Chunk ID Preservation: PASS"
        )

        print(
            "Hybrid Migration: PASS"
        )

        print(
            "Original Collection Preserved: PASS"
        )

    finally:

        if target is not None:
            target.close()

        source.close()


if __name__ == "__main__":

    main()