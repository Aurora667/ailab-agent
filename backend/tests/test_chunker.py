"""
AILab RAG - 文档加载与切分测试。

测试内容：
1. Markdown 文件加载
2. YAML 元数据解析
3. Chunk 数量与长度统计
4. Chunk ID 唯一性
5. 原文行号定位校验
6. 切分结果 JSON 导出

不调用 Embedding API，不写入 Milvus。
"""

import sys
import json
import hashlib

from pathlib import Path
from dataclasses import asdict
from collections import Counter


# 支持 VS Code 直接运行
BACKEND_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(BACKEND_DIR))


from rag.text.config import (
    DOCUMENTS_DIR,
    CHUNKS_DIR,
    CHUNK_SIZE,
    CHUNK_OVERLAP,
)

from rag.text.function_01_document_loader import load_documents
from rag.text.function_02_chunker import chunk_documents


def main():

    print("=" * 60)
    print("AILab Document Chunking Test")
    print("=" * 60)

    # --------------------------------------------------
    # 1. 加载文档
    # --------------------------------------------------

    print("\n[1] Loading Documents")

    documents = load_documents()

    print(f"Documents Directory: {DOCUMENTS_DIR}")
    print(f"Document Count: {len(documents)}")

    if len(documents) != 5:
        raise RuntimeError(
            "Expected 5 Markdown documents for this demo."
        )

    for doc in documents:

        print(f"\nDocument ID: {doc.doc_id}")
        print(f"Title: {doc.title}")
        print(f"Version: {doc.version}")
        print(f"File: {doc.file_name}")
        print(f"Body Start Line: {doc.body_start_line}")
        print(f"SHA256: {doc.source_sha256[:16]}...")


    # --------------------------------------------------
    # 2. 文档切分
    # --------------------------------------------------

    print("\n[2] Chunking Documents")

    print(f"Chunk Size: {CHUNK_SIZE}")
    print(f"Chunk Overlap: {CHUNK_OVERLAP}")

    chunks = chunk_documents(documents)

    if not chunks:
        raise RuntimeError("No chunks generated.")

    counts = Counter(
        chunk.doc_id
        for chunk in chunks
    )

    for doc in documents:

        print(
            f"{doc.doc_id}: "
            f"{counts[doc.doc_id]} chunks"
        )

        assert counts[doc.doc_id] > 0

    print(f"Total Chunks: {len(chunks)}")


    # --------------------------------------------------
    # 3. Chunk 长度统计
    # --------------------------------------------------

    print("\n[3] Chunk Statistics")

    lengths = [
        len(chunk.text)
        for chunk in chunks
    ]

    print(f"Min Length: {min(lengths)}")
    print(f"Max Length: {max(lengths)}")

    print(
        f"Average Length: "
        f"{sum(lengths) / len(lengths):.2f}"
    )

    oversized = [
        chunk.chunk_id
        for chunk in chunks
        if len(chunk.text) > CHUNK_SIZE
    ]

    print(f"Oversized Chunks: {oversized}")


    # --------------------------------------------------
    # 4. 校验 Chunk ID
    # --------------------------------------------------

    print("\n[4] Chunk ID Validation")

    ids = [
        chunk.chunk_id
        for chunk in chunks
    ]

    assert len(ids) == len(set(ids)), (
        "Duplicate Chunk ID detected."
    )

    print("Chunk ID Validation: PASS")


    # --------------------------------------------------
    # 5. 校验原文定位
    # --------------------------------------------------

    print("\n[5] Source Line Validation")

    sources = {}

    for doc in documents:

        path = DOCUMENTS_DIR / doc.file_name

        raw = path.read_bytes()

        actual_hash = hashlib.sha256(
            raw
        ).hexdigest()

        assert actual_hash == doc.source_sha256, (
            f"Source file changed: {doc.file_name}"
        )

        sources[doc.file_name] = (
            raw.decode("utf-8-sig").splitlines()
        )

    for chunk in chunks:

        original_lines = sources[
            chunk.file_name
        ]

        assert (
            1 <= chunk.start_line
            <= chunk.end_line
            <= len(original_lines)
        ), f"Invalid line range: {chunk.chunk_id}"

        original_text = "\n".join(
            original_lines[
                chunk.start_line - 1:
                chunk.end_line
            ]
        )

        assert original_text == chunk.text, (
            f"Source mismatch: {chunk.chunk_id}"
        )

    print(
        f"Source Line Validation: "
        f"PASS ({len(chunks)}/{len(chunks)})"
    )


    # --------------------------------------------------
    # 6. 展示 GPU 资源管理文档的 Chunk
    # --------------------------------------------------

    print("\n[6] Sample Chunks")

    gpu_chunks = [
        chunk
        for chunk in chunks
        if chunk.doc_id == "INFRA-001"
    ]

    for chunk in gpu_chunks:

        print("\n" + "-" * 60)

        print(f"Chunk ID: {chunk.chunk_id}")
        print(f"Section: {chunk.section}")

        print(
            f"Source Lines: "
            f"{chunk.start_line}-{chunk.end_line}"
        )

        print(f"Length: {len(chunk.text)}")

        print("\nOriginal Text:")
        print(chunk.text)

        print("\nEmbedding Text:")
        print(chunk.embedding_text)


    # --------------------------------------------------
    # 7. 导出 JSON
    # --------------------------------------------------

    print("\n[7] Exporting Chunks")

    CHUNKS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    output_path = CHUNKS_DIR / "chunks.json"

    records = []

    for chunk in chunks:

        record = asdict(chunk)

        record["embedding_text"] = (
            chunk.embedding_text
        )

        records.append(record)

    output_path.write_text(
        json.dumps(
            records,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"Output File: {output_path}")
    print(f"Exported Chunks: {len(records)}")


    # --------------------------------------------------
    # 8. 测试结果
    # --------------------------------------------------

    print("\n[8] Test Result")

    print("SUCCESS: Document chunking completed.")

    print("=" * 60)


if __name__ == "__main__":
    main()