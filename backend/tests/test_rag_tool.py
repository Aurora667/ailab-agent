"""
AILab RAG - Agent Tool 独立测试。

测试内容：
1. Tool 输入参数结构
2. 模拟 Agent Tool Call
3. 验证 ToolMessage.content
4. 验证 ToolMessage.artifact
5. 验证 Citation ID 一致性
6. 验证多次检索编号不会冲突

不调用 LLM，不修改 Milvus 数据。
"""

import sys
import json

from pathlib import Path


# 支持 VS Code 直接运行当前文件
BACKEND_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(BACKEND_DIR))


from langchain_core.messages import ToolMessage

from tools.rag_tools import search_knowledge


# --------------------------------------------------
# 1. 模拟 Agent 工具调用
# --------------------------------------------------

def invoke_tool(
    query: str,
    tool_call_id: str,
) -> ToolMessage:

    tool_call = {
        "name": "search_knowledge",
        "args": {
            "query": query,
        },
        "id": tool_call_id,
        "type": "tool_call",
    }

    result = search_knowledge.invoke(
        tool_call
    )

    if not isinstance(result, ToolMessage):
        raise RuntimeError(
            "Expected a ToolMessage result."
        )

    if result.tool_call_id != tool_call_id:
        raise RuntimeError(
            "Tool call ID mismatch."
        )

    return result


# --------------------------------------------------
# 2. 校验工具返回内容
# --------------------------------------------------

def validate_result(
    result: ToolMessage,
) -> set[str]:

    if result.status != "success":
        raise RuntimeError(
            "Tool execution failed."
        )

    if not isinstance(result.artifact, dict):
        raise RuntimeError(
            "Tool artifact is missing."
        )

    artifact = result.artifact

    if (
        artifact["type"]
        != "ailab_knowledge_citations"
    ):
        raise RuntimeError(
            "Invalid artifact type."
        )

    citations = artifact["citations"]

    if not citations:
        raise RuntimeError(
            "No citation evidence returned."
        )

    # 解析给 LLM 的知识上下文
    context = json.loads(result.content)

    context_ids = [
        item["source_id"]
        for item in context
    ]

    # 获取 Artifact 中的证据编号
    citation_ids = set(citations.keys())

    # 检查 Context 与 Artifact 是否对应
    if set(context_ids) != citation_ids:
        raise RuntimeError(
            "Context and citation IDs mismatch."
        )

    if len(context_ids) != len(citations):
        raise RuntimeError(
            "Duplicate context IDs detected."
        )

    search_id = artifact["search_id"]

    # 校验每条引用数据
    for citation_id, evidence in citations.items():

        if evidence["citation_id"] != citation_id:
            raise RuntimeError(
                "Invalid citation ID."
            )

        if not citation_id.startswith(
            f"S{search_id}_"
        ):
            raise RuntimeError(
                "Invalid citation namespace."
            )

        expected_path = (
            "/knowledge/documents/"
            f"{evidence['doc_id']}/download"
        )

        if (
            evidence["download_path"]
            != expected_path
        ):
            raise RuntimeError(
                "Invalid download path."
            )

    # 确保 LLM 看到的证据与 Artifact 原文一致
    for item in context:

        evidence = citations[
            item["source_id"]
        ]

        if item["content"] != evidence["quote"]:
            raise RuntimeError(
                "Citation content mismatch."
            )

    # 确保 Artifact 可以 JSON 序列化
    json.dumps(
        artifact,
        ensure_ascii=False,
        allow_nan=False,
    )

    return citation_ids


# --------------------------------------------------
# 3. 展示 ToolMessage
# --------------------------------------------------

def print_result(
    result: ToolMessage,
):

    artifact = result.artifact

    print("\nToolMessage Type:")
    print(type(result).__name__)

    print(
        f"\nTool Call ID: "
        f"{result.tool_call_id}"
    )

    print(
        f"Search ID: "
        f"{artifact['search_id']}"
    )

    print(
        f"Service Time: "
        f"{artifact['retrieval_ms']:.2f}ms"
    )

    print("\n[ToolMessage.content - LLM Context]")

    print(result.content)

    print("\n[ToolMessage.artifact - Citation Metadata]")

    print(
        json.dumps(
            artifact,
            ensure_ascii=False,
            indent=2,
        )
    )


# --------------------------------------------------
# 4. 主测试流程
# --------------------------------------------------

def main():

    print("=" * 60)
    print("AILab RAG Tool Test")
    print("=" * 60)

    # 展示 Tool 信息
    print("\n[1] Tool Information")

    print(f"Tool Name: {search_knowledge.name}")

    print(
        f"Response Format: "
        f"{search_knowledge.response_format}"
    )

    print("\nTool Input Schema:")

    print(
        json.dumps(
            search_knowledge.args,
            ensure_ascii=False,
            indent=2,
        )
    )

    # --------------------------------------------------
    # 第一次工具调用
    # --------------------------------------------------

    print("\n" + "=" * 60)
    print("[2] First Tool Call")

    query1 = (
        "分类任务如何划分训练集和测试集，"
        "如何防止数据泄漏？"
    )

    print(f"Query: {query1}")

    result1 = invoke_tool(
        query=query1,
        tool_call_id="call_rag_test_001",
    )

    ids1 = validate_result(result1)

    print_result(result1)

    print("\nFirst Tool Call Validation: PASS")

    # --------------------------------------------------
    # 第二次工具调用
    # --------------------------------------------------

    print("\n" + "=" * 60)
    print("[3] Second Tool Call")

    query2 = (
        "公司同时使用两张GPU训练模型，"
        "需要提前申请吗？"
    )

    print(f"Query: {query2}")

    result2 = invoke_tool(
        query=query2,
        tool_call_id="call_rag_test_002",
    )

    ids2 = validate_result(result2)

    print_result(result2)

    print("\nSecond Tool Call Validation: PASS")

    # --------------------------------------------------
    # 检查多次检索的 Citation ID
    # --------------------------------------------------

    print("\n" + "=" * 60)
    print("[4] Citation Namespace Validation")

    print(f"First Search Citations: {len(ids1)}")

    print(f"Second Search Citations: {len(ids2)}")

    collisions = ids1.intersection(ids2)

    print(
        f"Citation ID Collisions: "
        f"{len(collisions)}"
    )

    if collisions:
        raise RuntimeError(
            f"Citation ID collision: {collisions}"
        )

    print("Namespace Validation: PASS")

    # --------------------------------------------------
    # 汇总
    # --------------------------------------------------

    print("\n" + "=" * 60)

    print("[Final RAG Tool Validation]")

    print("Tool Execution: PASS")

    print("ToolMessage Content: PASS")

    print("ToolMessage Artifact: PASS")

    print("Citation Mapping: PASS")

    print("Download Path: PASS")

    print("JSON Serialization: PASS")

    print("Multiple Tool Calls: PASS")

    print("Citation Namespace: PASS")

    print(
        "\nSUCCESS: "
        "RAG tool integration test passed."
    )

    print("=" * 60)


if __name__ == "__main__":
    main()