"""
AILab Agent - 真实 RAG 集成测试。

测试内容：
1. DeepSeek 自主选择 RAG Tool
2. Supervisor 获取 ToolMessage
3. Citation Artifact 是否保留
4. 最终回答是否包含引用标记
5. 引用编号与真实证据是否一致
"""

import sys
import re

from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(BACKEND_DIR))


from langchain_core.messages import (
    AIMessage,
    ToolMessage,
)

from agent import agent, langfuse


# 匹配双中括号引用标记
CITATION_PATTERN = re.compile(
    r"\[\[([^\[\]\n]+)\]\]"
)

# 校验实际 Source ID 格式
SOURCE_ID_PATTERN = re.compile(
    r"S[0-9a-f]{12}_[1-9][0-9]*"
)


def get_message_text(message):

    if isinstance(message.content, str):
        return message.content

    if isinstance(message.content, list):

        return "\n".join(
            block
            if isinstance(block, str)
            else block.get("text", "")
            for block in message.content
            if isinstance(block, str)
            or (
                isinstance(block, dict)
                and block.get("type") == "text"
            )
        )

    return ""


def main():

    query = (
        "根据AILab内部建模规范和数据预处理规范，"
        "告诉我分类任务如何划分训练集和测试集，"
        "以及如何防止数据泄漏。"
        "请引用实际检索到的文档。"
    )

    print("=" * 60)
    print("AILab Agent RAG Integration Test")
    print("=" * 60)

    print(f"\nQuery: {query}")

    # --------------------------------------------------
    # 1. 调用真实 Supervisor
    # --------------------------------------------------

    result = agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": query,
                }
            ]
        },
        config={
            "run_name": "ailab-agent-rag-test"
        }
    )

    messages = result["messages"]

    # --------------------------------------------------
    # 2. 检查 Agent 实际调用的工具
    # --------------------------------------------------

    print("\n[1] Agent Tool Calls")

    tool_calls = []

    for message in messages:

        if isinstance(message, AIMessage):

            for call in message.tool_calls:

                tool_calls.append(call["name"])

                print(
                    f"Tool: {call['name']}"
                )

                print(
                    f"Arguments: {call['args']}"
                )

    if "search_knowledge" not in tool_calls:
        raise RuntimeError(
            "Agent did not call search_knowledge."
        )

    print("RAG Tool Selection: PASS")

    # --------------------------------------------------
    # 3. 提取真实 Citation Artifact
    # --------------------------------------------------

    print("\n[2] Extracting Citation Artifacts")

    citations = {}
    rag_tool_count = 0

    for message in messages:

        if not isinstance(message, ToolMessage):
            continue

        artifact = message.artifact

        if not isinstance(artifact, dict):
            continue

        if (
            artifact.get("type")
            != "ailab_knowledge_citations"
        ):
            continue

        rag_tool_count += 1

        search_id = artifact["search_id"]

        print(f"Search ID: {search_id}")

        for citation_id, evidence in (
            artifact["citations"].items()
        ):

            if citation_id in citations:

                if citations[citation_id] != evidence:
                    raise RuntimeError(
                        f"Citation collision: {citation_id}"
                    )

            citations[citation_id] = evidence

            print(
                f"  {citation_id} -> "
                f"{evidence['chunk_id']}"
            )

    if not citations:
        raise RuntimeError(
            "No Citation Artifact found in agent messages."
        )

    print(f"RAG Tool Results: {rag_tool_count}")

    print(
        f"Available Citations: {len(citations)}"
    )

    print("Artifact Extraction: PASS")

    # --------------------------------------------------
    # 4. 获取最终回答
    # --------------------------------------------------

    print("\n[3] Final Agent Answer")

    final_message = messages[-1]

    if not isinstance(final_message, AIMessage):
        raise RuntimeError(
            "Agent did not return a final AIMessage."
        )

    if final_message.tool_calls:
        raise RuntimeError(
            "Agent stopped before final answer generation."
        )

    answer = get_message_text(final_message)

    print()
    print(answer)

    # --------------------------------------------------
    # 5. 提取最终回答中的引用编号
    # --------------------------------------------------

    print("\n[4] Validating Inline Citations")

    citation_groups = CITATION_PATTERN.findall(
        answer
    )

    used_ids = set()

    for group in citation_groups:

        source_ids = [
            value.strip()
            for value in group.split(",")
        ]

        for source_id in source_ids:

            if not SOURCE_ID_PATTERN.fullmatch(
                source_id
            ):
                raise RuntimeError(
                    f"Invalid citation format: {source_id}"
                )

            if source_id not in citations:
                raise RuntimeError(
                    f"Unknown citation ID: {source_id}"
                )

            used_ids.add(source_id)

    if not used_ids:
        raise RuntimeError(
            "Final answer has no valid inline citations."
        )

    # --------------------------------------------------
    # 6. 展示最终实际引用的文档
    # --------------------------------------------------

    print("\n[5] Used Citation Evidence")

    used_documents = set()

    for citation_id in sorted(used_ids):

        evidence = citations[citation_id]

        used_documents.add(
            evidence["doc_id"]
        )

        print("\n" + "-" * 60)

        print(f"Citation ID: {citation_id}")

        print(
            f"Document ID: {evidence['doc_id']}"
        )

        print(
            f"Chunk ID: {evidence['chunk_id']}"
        )

        print(
            f"Download Path: "
            f"{evidence['download_path']}"
        )

        print("\nOriginal Evidence:")

        print(evidence["quote"])

    # 验证本次跨文档测试
    expected_documents = {
        "ML-001",
        "DATA-001",
    }

    missing_documents = (
        expected_documents - used_documents
    )

    if missing_documents:
        raise RuntimeError(
            "Expected source documents were not cited: "
            f"{sorted(missing_documents)}"
        )

    # --------------------------------------------------
    # 7. 汇总结果
    # --------------------------------------------------

    print("\n" + "=" * 60)

    print("[Final Agent RAG Validation]")

    print("RAG Tool Selection: PASS")

    print("Artifact Extraction: PASS")

    print("Citation Format: PASS")

    print("Citation ID Mapping: PASS")

    print("Cross-document Citation: PASS")

    print(
        f"Available Citations: {len(citations)}"
    )

    print(
        f"Used Citations: {len(used_ids)}"
    )

    print(
        f"Used Documents: {len(used_documents)}"
    )

    print(
        "Unknown Citation IDs: 0"
    )

    print(
        "\nSUCCESS: Agent RAG integration passed."
    )

    print("=" * 60)


if __name__ == "__main__":

    try:

        main()

    finally:

        langfuse.flush()