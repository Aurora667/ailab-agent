"""AILab - PTC Artifact Capture Test."""

import asyncio
import json
import uuid

from langchain.agents import create_agent
from langchain.tools import ToolRuntime, tool

from langchain_core.messages import (
    AIMessage,
    ToolMessage,
)

from langchain_core.language_models.fake_chat_models import (
    FakeMessagesListChatModel,
)

from langchain_quickjs import CodeInterpreterMiddleware

from ptc.artifact_bridge import (
    PTCArtifactMiddleware,
    require_artifact_scope,
    publish_artifact,
    iter_message_artifacts,
    PTC_ARTIFACT_TYPE,
)

from tools.workspace_tools import (
    WorkspaceToolSource,
    resolve_workspace_source,
)


FILE_ID = "a" * 32

TASK_ID = "b" * 32


class ProbeModel(FakeMessagesListChatModel):

    def bind_tools(self, tools, **kwargs):
        return self


# ==================================================
# 1. Mock Workspace Tool
# ==================================================

@tool(
    "run_workspace_agent",
    response_format="content_and_artifact",
)
async def mock_workspace(
    action: str,
    runtime: ToolRuntime,
):
    """模拟 Workspace 文件生成与历史文件读取。"""

    require_artifact_scope(
        runtime,
        "run_workspace_agent",
    )

    thread_id = (
        runtime.config["configurable"]["thread_id"]
    )

    if action == "create":

        artifact = {
            "type": "ailab_generated_files",
            "thread_id": thread_id,
            "task_id": TASK_ID,
            "files": [
                {
                    "file_id": FILE_ID,
                    "filename": "probe.csv",
                    "size_bytes": 128,
                }
            ],
        }

        publish_artifact(
            runtime,
            "run_workspace_agent",
            artifact,
        )

        return "FILE_CREATED", artifact

    if action == "reuse":

        reference = resolve_workspace_source(
            source=WorkspaceToolSource(
                kind="artifact",
                file_id=FILE_ID,
            ),
            runtime=runtime,
            thread_id=thread_id,
        )

        assert reference.task_id == TASK_ID

        return "FILE_REUSED", None

    raise ValueError("Unknown action")


# ==================================================
# 2. Mock Knowledge Tool
# ==================================================

@tool(
    "query_knowledge_agent",
    response_format="content_and_artifact",
)
async def mock_knowledge(
    question: str,
    runtime: ToolRuntime,
):
    """模拟带真实引用结构的知识库结果。"""

    require_artifact_scope(
        runtime,
        "query_knowledge_agent",
    )

    citation_id = "S123456789abc_1"

    artifact = {
        "type": "ailab_knowledge_citations",
        "citations": {
            citation_id: {
                "citation_id": citation_id,
                "quote": "PRIVATE_ARTIFACT_PROBE",
            }
        },
    }

    publish_artifact(
        runtime,
        "query_knowledge_agent",
        artifact,
    )

    return "KNOWLEDGE_OK", artifact


# ==================================================
# 3. Fake model responses
# ==================================================

def code_message(code, call_id):

    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "run_code",
                "args": {
                    "code": code,
                },
                "id": call_id,
                "type": "tool_call",
            }
        ],
    )


async def run_test(thread_id):

    model = ProbeModel(
        responses=[
            code_message(
                """
const created = await tools.runWorkspaceAgent({
    action: "create"
});

const reused = await tools.runWorkspaceAgent({
    action: "reuse"
});

const knowledge = await tools.queryKnowledgeAgent({
    question: "probe"
});

({created, reused, knowledge});
""",
                "call_ptc_001",
            ),

            code_message(
                """
await tools.runWorkspaceAgent({
    action: "reuse"
});
""",
                "call_ptc_002",
            ),

            AIMessage(
                content="Test completed"
            ),
        ]
    )

    agent = create_agent(
        model=model,
        tools=[
            mock_workspace,
            mock_knowledge,
        ],
        middleware=[
            PTCArtifactMiddleware(),

            CodeInterpreterMiddleware(
                tool_name="run_code",
                ptc=[
                    "run_workspace_agent",
                    "query_knowledge_agent",
                ],
                subagents=False,
                mode="call",
                timeout=10.0,
                max_ptc_calls=10,
            ),
        ],
    )

    result = await agent.ainvoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": "Artifact capture test",
                }
            ]
        },
        config={
            "configurable": {
                "thread_id": thread_id,
            },
            "recursion_limit": 20,
        },
    )

    messages = result["messages"]

    outputs = [
        message
        for message in messages
        if isinstance(message, ToolMessage)
    ]

    assert len(outputs) == 2

    first, second = outputs

    assert first.name == "run_code"

    assert "FILE_CREATED" in str(first.content)
    assert "FILE_REUSED" in str(first.content)
    assert "KNOWLEDGE_OK" in str(first.content)

    assert "PRIVATE_ARTIFACT_PROBE" not in (
        str(first.content)
    )

    assert first.artifact["type"] == (
        PTC_ARTIFACT_TYPE
    )

    assert first.artifact["thread_id"] == thread_id

    assert len(first.artifact["entries"]) == 2

    assert "FILE_REUSED" in str(second.content)

    assert second.artifact is None

    files = list(iter_message_artifacts(
        messages,
        "run_workspace_agent",
    ))

    citations = list(iter_message_artifacts(
        messages,
        "query_knowledge_agent",
    ))

    assert len(files) == 1
    assert len(citations) == 1

    assert files[0]["thread_id"] == thread_id

    print("[PASS] Artifact capture")
    print("[PASS] Workspace same-call reference")
    print("[PASS] Workspace historical reference")
    print("[PASS] Knowledge citation preserved")
    print("[PASS] Artifact excluded from content")
    print("[PASS] Thread ID preserved")

    print(json.dumps(
        first.artifact,
        indent=2,
        ensure_ascii=False,
    ))


async def main():

    print("=" * 60)
    print("AILab - PTC Artifact Capture Test")
    print("=" * 60)

    await run_test(
        uuid.uuid4().hex
    )

    # 验证不同会话的并发执行。
    await asyncio.gather(
        run_test(uuid.uuid4().hex),
        run_test(uuid.uuid4().hex),
    )

    print("[PASS] Concurrent thread isolation")

    print(
        "ALL PTC ARTIFACT CAPTURE TESTS PASSED"
    )


if __name__ == "__main__":

    asyncio.run(main())