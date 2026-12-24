
"""
AILab RAG - Embedding API 测试

测试内容：
1. 配置读取
2. 单条文本向量化
3. 批量文本向量化
4. 向量维度检查
5. 余弦相似度测试
"""

import sys
from pathlib import Path
from math import sqrt
from time import perf_counter


# 支持直接使用 VS Code 运行当前测试文件
BACKEND_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(BACKEND_DIR))


from rag.text.config import (
    ENV_FILE,
    DOCUMENTS_DIR,
    DASHSCOPE_API_KEY,
    DASHSCOPE_BASE_URL,
    DASHSCOPE_EMBEDDING_MODEL,
)

from rag.text.function_03_embeddings import DashScopeEmbedding


def cosine_similarity(
    vector_a: list[float],
    vector_b: list[float]
) -> float:
    """计算两个向量的余弦相似度。"""

    if len(vector_a) != len(vector_b):
        raise ValueError("Vector dimension mismatch.")

    dot_product = sum(
        a * b
        for a, b in zip(vector_a, vector_b)
    )

    norm_a = sqrt(
        sum(a * a for a in vector_a)
    )

    norm_b = sqrt(
        sum(b * b for b in vector_b)
    )

    if norm_a == 0 or norm_b == 0:
        raise ValueError("Zero-norm vector.")

    return dot_product / (norm_a * norm_b)


def main():
    print("=" * 60)
    print("AILab Embedding API Test")
    print("=" * 60)

    # --------------------------------------------------
    # 1. 配置检查
    # --------------------------------------------------

    print("\n[1] Configuration")

    print(f"ENV File: {ENV_FILE}")

    print(f"ENV Exists: {ENV_FILE.is_file()}")

    print(f"Documents Directory: {DOCUMENTS_DIR}")

    print(f"Documents Exists: {DOCUMENTS_DIR.is_dir()}")

    print(
        f"Markdown Count: "
        f"{len(list(DOCUMENTS_DIR.glob('*.md')))}"
    )

    print(
        f"API Key Loaded: "
        f"{bool(DASHSCOPE_API_KEY)}"
    )

    print(f"Base URL: {DASHSCOPE_BASE_URL}")

    print(f"Model: {DASHSCOPE_EMBEDDING_MODEL}")


    embedding = DashScopeEmbedding()

    try:

        # --------------------------------------------------
        # 2. 单条查询向量化
        # --------------------------------------------------

        print("\n[2] Query Embedding")

        query = "GPU训练任务需要提前申请吗？"

        start_time = perf_counter()

        query_vector = embedding.embed_query(query)

        elapsed = perf_counter() - start_time

        print(f"Query: {query}")

        print(f"Dimension: {len(query_vector)}")

        print(f"API Time: {elapsed:.3f}s")

        print(f"First 10 Values: {query_vector[:10]}")


        # --------------------------------------------------
        # 3. 批量文档向量化
        # --------------------------------------------------

        print("\n[3] Batch Document Embedding")

        documents = [
            "预计单次连续占用共享GPU超过30分钟的训练任务，"
            "必须提前提交资源申请。",

            "分类任务默认采用80%的训练集和20%的测试集，"
            "并使用分层抽样。",

            "普通实验记录默认保存180天，"
            "真实训练需要归档模型文件和评估指标。",

            "今天天气晴朗，适合外出散步和旅行。",
        ]

        start_time = perf_counter()

        document_vectors = embedding.embed_documents(
            documents
        )

        elapsed = perf_counter() - start_time

        print(f"Document Count: {len(documents)}")

        print(f"Vector Count: {len(document_vectors)}")

        print(f"Batch API Time: {elapsed:.3f}s")

        print(
            f"Vector Dimensions: "
            f"{[len(v) for v in document_vectors]}"
        )


        # --------------------------------------------------
        # 4. 余弦相似度计算
        # --------------------------------------------------

        print("\n[4] Cosine Similarity")

        results = []

        for index, vector in enumerate(document_vectors):

            score = cosine_similarity(
                query_vector,
                vector
            )

            results.append(
                {
                    "index": index,
                    "text": documents[index],
                    "score": score,
                }
            )

        results.sort(
            key=lambda item: item["score"],
            reverse=True
        )

        for rank, item in enumerate(results, start=1):

            print(f"\nRank {rank}")

            print(f"Score: {item['score']:.6f}")

            print(f"Text: {item['text']}")


        # --------------------------------------------------
        # 5. 最终结果
        # --------------------------------------------------

        print("\n[5] Test Result")

        print(f"Embedding Dimension: {embedding.dimension}")

        if results[0]["index"] == 0:
            print("Semantic Ranking: PASS")
        else:
            print("Semantic Ranking: CHECK REQUIRED")

        print("SUCCESS: Embedding API is available.")

    finally:
        embedding.close()

        print("\nEmbedding client closed.")
        print("=" * 60)


if __name__ == "__main__":
    main()