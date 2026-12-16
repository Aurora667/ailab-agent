
"""
AILab RAG - Milvus 数据库连接测试

功能：
1. 测试 Milvus SDK 连接
2. 获取服务端版本
3. 获取 Collection 列表
4. 统计连接耗时

本脚本只执行只读操作，不修改数据库。
"""

from time import perf_counter

import pymilvus
from pymilvus import MilvusClient


MILVUS_URI = "http://127.0.0.1:19530"


def main():
    print("=" * 60)
    print("AILab Milvus Connection Test")
    print("=" * 60)

    client = None

    try:
        # 1. 检查客户端版本
        print("\n[1] Client Information")
        print(f"PyMilvus Version: {pymilvus.__version__}")
        print(f"Milvus URI: {MILVUS_URI}")

        # 2. 创建客户端连接
        print("\n[2] Connecting to Milvus...")

        start_time = perf_counter()

        client = MilvusClient(
            uri=MILVUS_URI,
            timeout=10,
        )

        elapsed = perf_counter() - start_time

        print(f"Connection Time: {elapsed:.3f}s")

        # 3. 获取服务端版本
        print("\n[3] Server Information")

        server_version = client.get_server_version(
            timeout=10
        )

        print(f"Milvus Server Version: {server_version}")

        # 4. 获取 Collection 列表
        print("\n[4] Collections")

        collections = client.list_collections(
            timeout=10
        )

        print(f"Collections: {collections}")
        print(f"Collection Count: {len(collections)}")

        # 5. 测试成功
        print("\n[5] Test Result")
        print("SUCCESS: Milvus connection is available.")

    except Exception as exc:
        print("\n[ERROR] Milvus connection failed.")
        print(f"Error Type: {type(exc).__name__}")
        print(f"Error Detail: {exc}")
        raise

    finally:
        if client is not None:
            client.close()

        print("\nConnection closed.")
        print("=" * 60)


if __name__ == "__main__":
    main()