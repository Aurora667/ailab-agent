"""
AILab RAG - Citation 引用证据测试。

测试：
1. 检索知识库
2. 构造 Citation 字典
3. 构造 LLM Context
4. 校验引用与原始文件的关联
5. 校验文件 SHA256
6. 展示文件下载地址
"""

import sys
import json
import hashlib

from pathlib import Path


# 支持 VS Code 直接运行
BACKEND_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(BACKEND_DIR))


from rag.text.config import (
    DOCUMENTS_DIR,
    RETRIEVAL_TOP_K,
)

from rag.text.function_05_retriever import KnowledgeRetriever

from rag.text.function_06_citations import (
    build_citations,
    build_context,
)


def validate_citation(evidence: dict) -> None:
    """校验引用证据与本地原始文件是否一致。"""

    root_dir = DOCUMENTS_DIR.resolve()

    file_path = (
        root_dir / evidence["file_name"]
    ).resolve()

    # 1. 检查文件路径
    if file_path.parent != root_dir:
        raise RuntimeError(
            "Invalid source file path."
        )

    # 2. 检查文件是否存在
    if not file_path.is_file():
        raise RuntimeError(
            f"Source file not found: {file_path}"
        )

    # 3. 校验原始文件 SHA256
    actual_sha256 = hashlib.sha256(
        file_path.read_bytes()
    ).hexdigest()

    if actual_sha256 != evidence["source_sha256"]:
        raise RuntimeError(
            f"Source file changed: "
            f"{evidence['file_name']}"
        )

    # 4. 校验引用的原文位置
    lines = file_path.read_text(
        encoding="utf-8-sig"
    ).splitlines()

    start_line = evidence["start_line"]

    end_line = evidence["end_line"]

    if not (
        1 <= start_line <= end_line <= len(lines)
    ):
        raise RuntimeError(
            "Invalid source line range."
        )

    source_text = "\n".join(
        lines[start_line - 1:end_line]
    )

    if source_text != evidence["quote"]:
        raise RuntimeError(
            f"Source text mismatch: "
            f"{evidence['chunk_id']}"
        )

    print(
        f"[PASS] "
        f"{evidence['citation_id']} | "
        f"{evidence['chunk_id']} | "
        f"Source verified"
    )


def main():

    print("=" * 60)
    print("AILab Citation Test")
    print("=" * 60)

    query = (
        "分类任务如何划分训练集和测试集，"
        "如何防止数据泄漏？"
    )

    print(f"\nQuery: {query}")

    # --------------------------------------------------
    # 1. 执行知识库检索
    # --------------------------------------------------

    print("\n[1] Retrieving Knowledge")

    retriever = KnowledgeRetriever()

    try:

        results = retriever.retrieve(
            query=query,
            top_k=RETRIEVAL_TOP_K,
        )

    finally:

        retriever.close()

    print(f"Retrieved Chunks: {len(results)}")

    if not results:
        raise RuntimeError(
            "No retrieved chunks."
        )

    # --------------------------------------------------
    # 2. 构造 Citation
    # --------------------------------------------------

    print("\n[2] Building Citations")

    citations = build_citations(results)

    print(
        f"Citation Count: {len(citations)}"
    )

    for citation_id, evidence in citations.items():

        print("\n" + "-" * 60)

        print(f"Citation ID: {citation_id}")

        print(
            f"Chunk ID: {evidence['chunk_id']}"
        )

        print(
            f"Document ID: {evidence['doc_id']}"
        )

        print(f"Title: {evidence['title']}")

        print(f"Section: {evidence['section']}")

        print(f"Score: {evidence['score']:.6f}")

        print(
            f"Source Lines: "
            f"{evidence['start_line']}-"
            f"{evidence['end_line']}"
        )

        print(
            f"Download Path: "
            f"{evidence['download_path']}"
        )

        print("\nOriginal Quote:")

        print(evidence["quote"])

    # --------------------------------------------------
    # 3. 校验原始文件和证据
    # --------------------------------------------------

    print("\n[3] Validating Source Files")

    for evidence in citations.values():

        validate_citation(evidence)

    # --------------------------------------------------
    # 4. 构造 LLM Context
    # --------------------------------------------------

    print("\n[4] LLM Context")

    context = build_context(citations)

    print(context)

    # --------------------------------------------------
    # 5. 输出前端 Citation Metadata
    # --------------------------------------------------

    print("\n[5] Frontend Citation Metadata")

    print(
        json.dumps(
            citations,
            ensure_ascii=False,
            indent=2,
        )
    )

    # --------------------------------------------------
    # 6. 输出测试结果
    # --------------------------------------------------

    print("\n" + "=" * 60)

    print("[Final Citation Validation]")

    print(f"Retrieved Chunks: {len(results)}")

    print(f"Citations: {len(citations)}")

    print(
        f"Source Validation: "
        f"{len(citations)}/{len(citations)} PASS"
    )

    print(
        "SUCCESS: Citation evidence constructed."
    )

    print("=" * 60)


if __name__ == "__main__":
    main()