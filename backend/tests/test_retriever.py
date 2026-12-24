"""
AILab RAG - 知识库检索测试。

运行方式：

自动评估模式：
python tests/test_retriever.py

交互查询模式：
python tests/test_retriever.py --interactive

仅执行检索，不重新入库，不修改业务数据。
"""

import sys
import argparse

from pathlib import Path
from time import perf_counter


# 支持 VS Code 直接运行
BACKEND_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(BACKEND_DIR))


from rag.text.config import RETRIEVAL_TOP_K
from rag.text.function_05_retriever import KnowledgeRetriever


# --------------------------------------------------
# 1. 定义测试问题
# --------------------------------------------------

TEST_CASES = [
    {
        "query": "公司同时使用两张GPU训练模型，需要提前申请吗？",
        "expected_doc_id": "INFRA-001",
        "expected_text": "2 张及以上 GPU",
    },
    {
        "query": "单个字段的缺失率达到多少时必须人工审查？",
        "expected_doc_id": "DATA-001",
        "expected_text": "30%",
    },
    {
        "query": "分类任务默认如何划分训练集和测试集？",
        "expected_doc_id": "ML-001",
        "expected_text": "80%",
    },
    {
        "query": "普通实验记录默认需要保存多长时间？",
        "expected_doc_id": "OPS-001",
        "expected_text": "180 天",
    },
    {
        "query": "TRAIN-004错误码是什么意思？",
        "expected_doc_id": "OPS-001",
        "expected_text": "超参数配置非法",
    },
]


# --------------------------------------------------
# 2. 检查是否命中预期证据
# --------------------------------------------------

def normalize_text(text: str) -> str:
    """忽略空白字符差异。"""

    return "".join(text.split())


def matches_expected(result, case) -> bool:

    correct_document = (
        result.chunk.doc_id
        == case["expected_doc_id"]
    )

    correct_evidence = (
        normalize_text(case["expected_text"])
        in normalize_text(result.chunk.text)
    )

    return correct_document and correct_evidence


# --------------------------------------------------
# 3. 打印检索结果
# --------------------------------------------------

def print_results(results):

    print(f"\nRetrieved Count: {len(results)}")

    for result in results:

        chunk = result.chunk

        print("\n" + "-" * 60)

        print(f"Rank: {result.rank}")
        print(f"Score: {result.score:.6f}")

        print(f"Chunk ID: {chunk.chunk_id}")
        print(f"Document ID: {chunk.doc_id}")
        print(f"Title: {chunk.title}")
        print(f"Section: {chunk.section}")
        print(f"Version: {chunk.version}")

        print(
            f"Source Lines: "
            f"{chunk.start_line}-{chunk.end_line}"
        )

        print(f"Source File: {chunk.file_name}")

        print("\nOriginal Text:")
        print(chunk.text)


# --------------------------------------------------
# 4. 自动检索评估
# --------------------------------------------------

def run_evaluation(
    retriever: KnowledgeRetriever,
    top_k: int,
):

    top1_hits = 0
    topk_hits = 0
    reciprocal_ranks = []
    elapsed_times = []

    for index, case in enumerate(
        TEST_CASES,
        start=1,
    ):

        print("\n" + "=" * 60)

        print(
            f"Test Case {index}/{len(TEST_CASES)}"
        )

        print(f"Query: {case['query']}")

        print(
            f"Expected Document: "
            f"{case['expected_doc_id']}"
        )

        print(
            f"Expected Evidence: "
            f"{case['expected_text']}"
        )

        # 执行检索
        start_time = perf_counter()

        results = retriever.retrieve(
            query=case["query"],
            top_k=top_k,
        )

        elapsed = perf_counter() - start_time

        elapsed_times.append(elapsed)

        print(f"\nRetrieval Time: {elapsed:.3f}s")

        # 展示完整检索结果
        print_results(results)

        # 查找第一条正确证据的排名
        expected_rank = next(
            (
                result.rank
                for result in results
                if matches_expected(result, case)
            ),
            None,
        )

        top1_match = expected_rank == 1

        topk_match = expected_rank is not None

        top1_hits += int(top1_match)
        topk_hits += int(topk_match)

        reciprocal_ranks.append(
            1 / expected_rank
            if expected_rank is not None
            else 0.0
        )

        print("\n" + "-" * 60)

        print(
            f"Expected Evidence Rank: {expected_rank}"
        )

        print(
            "Top 1 Validation: "
            + ("PASS" if top1_match else "MISS")
        )

        print(
            f"Top {top_k} Validation: "
            + ("PASS" if topk_match else "MISS")
        )

    # 汇总评估结果
    total = len(TEST_CASES)

    hit_at_1 = top1_hits / total
    hit_at_k = topk_hits / total

    mrr = sum(reciprocal_ranks) / total

    avg_time = sum(elapsed_times) / total

    print("\n" + "=" * 60)
    print("[Final Retrieval Evaluation]")

    print(f"Total Test Cases: {total}")

    print(f"Top 1 Hits: {top1_hits}/{total}")
    print(f"Top {top_k} Hits: {topk_hits}/{total}")

    print(f"Hit@1: {hit_at_1:.2%}")
    print(f"Hit@{top_k}: {hit_at_k:.2%}")

    print(f"MRR@{top_k}: {mrr:.4f}")

    print(f"Average Retrieval Time: {avg_time:.3f}s")

    if topk_hits == total:

        print(
            "\nSUCCESS: "
            "All expected evidence was retrieved."
        )

    else:

        print(
            "\nCHECK REQUIRED: "
            "Some expected evidence was not retrieved."
        )


# --------------------------------------------------
# 5. 交互式查询
# --------------------------------------------------

def run_interactive(
    retriever: KnowledgeRetriever,
    top_k: int,
):

    print("\nInteractive Retrieval Mode")
    print(f"Top K: {top_k}")
    print("Enter 'exit' to quit.")

    while True:

        print("\n" + "=" * 60)

        try:
            query = input("User Query: ").strip()

        except (EOFError, KeyboardInterrupt):
            break

        if query.lower() in ("exit", "quit"):
            break

        if not query:
            continue

        try:

            start_time = perf_counter()

            results = retriever.retrieve(
                query=query,
                top_k=top_k,
            )

            elapsed = perf_counter() - start_time

            print(f"\nRetrieval Time: {elapsed:.3f}s")

            print_results(results)

        except Exception as exc:

            print(
                f"\n[ERROR] "
                f"{type(exc).__name__}: {exc}"
            )


# --------------------------------------------------
# 6. 程序入口
# --------------------------------------------------

def main():

    parser = argparse.ArgumentParser(
        description="AILab RAG Retrieval Test"
    )

    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Run interactive retrieval mode.",
    )

    parser.add_argument(
        "--top-k",
        type=int,
        default=RETRIEVAL_TOP_K,
        help="Number of retrieved chunks.",
    )

    args = parser.parse_args()

    if args.top_k <= 0:
        parser.error("--top-k must be positive.")

    print("=" * 60)
    print("AILab Knowledge Retriever Test")
    print("=" * 60)

    print("\nInitializing Retriever...")

    retriever = KnowledgeRetriever()

    try:

        print("Retriever initialized successfully.")

        print(f"Top K: {args.top_k}")

        print(
            f"Collection Entities: "
            f"{retriever.store.count()}"
        )

        if args.interactive:

            run_interactive(
                retriever,
                args.top_k,
            )

        else:

            run_evaluation(
                retriever,
                args.top_k,
            )

    finally:

        retriever.close()

        print("\nRetriever closed.")
        print("=" * 60)


if __name__ == "__main__":
    main()