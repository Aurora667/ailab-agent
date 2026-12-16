"""
AILab RAG - 知识库批量入库。

执行流程：
1. 加载原始 Markdown
2. 执行文档切分
3. 批量调用 Embedding API
4. 创建 Milvus Collection
5. 批量写入向量及元数据
6. 验证数据库记录数量

运行方式：
python -m rag.ingestion
"""

from time import perf_counter
from collections import Counter

from .config import (
    DOCUMENTS_DIR,
    EMBEDDING_DIMENSION,
    EMBEDDING_BATCH_SIZE,
    MILVUS_COLLECTION_NAME,
    MILVUS_INDEX_TYPE,
    MILVUS_METRIC_TYPE,
)

from .function_01_document_loader import load_documents
from .function_02_chunker import chunk_documents
from .function_03_embeddings import DashScopeEmbedding
from .function_04_vector_store import MilvusVectorStore


def main():

    total_start = perf_counter()

    print("=" * 60)
    print("AILab Knowledge Base Ingestion")
    print("=" * 60)

    # --------------------------------------------------
    # 1. 加载文档
    # --------------------------------------------------

    print("\n[1] Loading Documents")

    documents = load_documents()

    print(f"Documents Directory: {DOCUMENTS_DIR}")
    print(f"Document Count: {len(documents)}")

    for doc in documents:
        print(f"  {doc.doc_id}: {doc.title}")

    # --------------------------------------------------
    # 2. 文档切分
    # --------------------------------------------------

    print("\n[2] Chunking Documents")

    chunks = chunk_documents(documents)

    if not chunks:
        raise RuntimeError("No chunks generated.")

    counts = Counter(
        chunk.doc_id
        for chunk in chunks
    )

    for doc_id, count in counts.items():
        print(f"  {doc_id}: {count} chunks")

    print(f"Total Chunks: {len(chunks)}")

    # 检查 Chunk ID
    chunk_ids = [
        chunk.chunk_id
        for chunk in chunks
    ]

    if len(chunk_ids) != len(set(chunk_ids)):
        raise RuntimeError("Duplicate chunk IDs.")

    # --------------------------------------------------
    # 3. 批量 Embedding
    # --------------------------------------------------

    print("\n[3] Generating Embeddings")

    embedding = DashScopeEmbedding()

    vectors = []

    embedding_start = perf_counter()

    try:

        print(f"Embedding Model: {embedding.model}")
        print(f"Expected Dimension: {EMBEDDING_DIMENSION}")
        print(f"Batch Size: {EMBEDDING_BATCH_SIZE}")

        total_batches = (
            len(chunks) + EMBEDDING_BATCH_SIZE - 1
        ) // EMBEDDING_BATCH_SIZE

        for batch_index, start in enumerate(
            range(
                0,
                len(chunks),
                EMBEDDING_BATCH_SIZE,
            ),
            start=1,
        ):

            batch = chunks[
                start:start + EMBEDDING_BATCH_SIZE
            ]

            texts = [
                chunk.embedding_text
                for chunk in batch
            ]

            batch_start = perf_counter()

            batch_vectors = embedding.embed_documents(
                texts
            )

            if len(batch_vectors) != len(batch):
                raise RuntimeError(
                    "Batch vector count mismatch."
                )

            vectors.extend(batch_vectors)

            batch_elapsed = (
                perf_counter() - batch_start
            )

            print(
                f"Batch {batch_index}/{total_batches}: "
                f"{len(batch_vectors)} vectors, "
                f"{batch_elapsed:.3f}s"
            )

        actual_dimension = embedding.dimension

        if actual_dimension != EMBEDDING_DIMENSION:

            raise RuntimeError(
                "Embedding dimension mismatch: "
                f"expected {EMBEDDING_DIMENSION}, "
                f"got {actual_dimension}"
            )

    finally:

        embedding.close()

    embedding_elapsed = (
        perf_counter() - embedding_start
    )

    print(f"Total Vectors: {len(vectors)}")
    print(f"Embedding Dimension: {actual_dimension}")
    print(f"Embedding Time: {embedding_elapsed:.3f}s")

    # --------------------------------------------------
    # 4. 初始化 Milvus
    # --------------------------------------------------

    print("\n[4] Initializing Milvus")

    store = MilvusVectorStore()

    try:

        print(f"Collection: {MILVUS_COLLECTION_NAME}")
        print(f"Index Type: {MILVUS_INDEX_TYPE}")
        print(f"Metric Type: {MILVUS_METRIC_TYPE}")

        created = store.ensure_collection()

        if created:
            print("Collection created successfully.")
        else:
            print("Using existing collection.")

        before_count = store.count()

        print(f"Entities Before Upsert: {before_count}")

        # --------------------------------------------------
        # 5. 写入向量及元数据
        # --------------------------------------------------

        print("\n[5] Upserting Chunks")

        upsert_start = perf_counter()

        upsert_count = store.upsert_chunks(
            chunks=chunks,
            vectors=vectors,
        )

        if upsert_count != len(chunks):
            raise RuntimeError("Upsert count mismatch.")

        store.flush()

        upsert_elapsed = (
            perf_counter() - upsert_start
        )

        print(f"Upsert Count: {upsert_count}")
        print(f"Upsert Time: {upsert_elapsed:.3f}s")

        # --------------------------------------------------
        # 6. 验证数据库数量
        # --------------------------------------------------

        print("\n[6] Validating Collection")

        after_count = store.count()

        print(f"Expected Entities: {len(chunks)}")
        print(f"Actual Entities: {after_count}")

        if after_count != len(chunks):

            raise RuntimeError(
                "Collection entity count mismatch. "
                "The collection may contain stale records."
            )

        print("Entity Count Validation: PASS")

        # --------------------------------------------------
        # 7. 最终结果
        # --------------------------------------------------

        total_elapsed = (
            perf_counter() - total_start
        )

        print("\n[7] Ingestion Result")

        print(f"Documents: {len(documents)}")
        print(f"Chunks: {len(chunks)}")
        print(f"Vectors: {len(vectors)}")
        print(f"Dimension: {actual_dimension}")
        print(f"Collection: {MILVUS_COLLECTION_NAME}")
        print(f"Total Time: {total_elapsed:.3f}s")

        print(
            "SUCCESS: Knowledge base ingestion completed."
        )

    finally:

        store.close()

        print("\nMilvus client closed.")

        print("=" * 60)


if __name__ == "__main__":
    main()