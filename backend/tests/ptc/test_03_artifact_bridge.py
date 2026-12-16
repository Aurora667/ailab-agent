"""AILab - PTC Runtime and Artifact Bridge Test."""

import asyncio
import json

from langchain.agents import create_agent
from langchain.tools import ToolRuntime, tool

from langchain_core.messages import (
    AIMessage,
    ToolMessage,
)

from langchain_core.language_models.fake_chat_models import (
    FakeMessagesListChatModel,
)

from langchain_quickjs import (
    CodeInterpreterMiddleware,
)


THREAD_ID = "ptc-artifact-test"

CONTENT_MARKER = "AILAB_PROBE_CONTENT"

ARTIFACT_MARKER = "AILAB_PROBE_ARTIFACT"

call_log = []


# ==================================================
# 1. Mock Agent-as-Tool
# ==================================================

@tool(
    response_format="content_and_artifact"
)
async def probe_artifact(
    label: str,
    runtime: ToolRuntime,
) -> tuple[str, dict]:
    """测试 PTC 的运行时上下文及 Artifact 传递。"""

    thread_id = (
        runtime.config
        .get("configurable", {})
        .get("thread_id")
    )

    call_log.append({
        "label": label,
        "thread_id": thread_id,
        "tool_call_id": runtime.tool_call_id,
        "state_messages": [
            {
                "type": message.type,
                "name": message.name,
            }
            for message in runtime.state.get(
                "messages", []
            )
        ],
    })

    return (
        f"{CONTENT_MARKER}:{label}",
        {
            "type": "ailab_probe",
            "marker": ARTIFACT_MARKER,
            "label": label,
            "file_id": "a" * 32,
        },
    )


# ==================================================
# 2. Deterministic test model
# ==================================================

class ProbeModel(FakeMessagesListChatModel):

    def bind_tools(self, tools, **kwargs):
        return self


def build_test_model(mode):

    if mode == "native":

        call = {
            "name": "probe_artifact",
            "args": {
                "label": "native",
            },
            "id": "native_call_001",
            "type": "tool_call",
        }

    else:

        call = {
            "name": "run_code",
            "args": {
                "code": """
const first = await tools.probeArtifact({
    label: "first"
});

const second = await tools.probeArtifact({
    label: "second"
});

({first, second});
"""
            },
            "id": "ptc_call_001",
            "type": "tool_call",
        }

    return ProbeModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[call],
            ),
            AIMessage(
                content="Probe completed"
            ),
        ]
    )


# ==================================================
# 3. Execute
# ==================================================

async def run_test(mode):

    call_log.clear()

    middleware = []

    if mode == "ptc":

        middleware.append(
            CodeInterpreterMiddleware(
                tool_name="run_code",
                ptc=["probe_artifact"],
                subagents=False,
                mode="call",
                timeout=10.0,
                max_ptc_calls=5,
                max_result_chars=8000,
            )
        )

    agent = create_agent(
        model=build_test_model(mode),
        tools=[probe_artifact],
        middleware=middleware,
    )

    result = await agent.ainvoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": "Artifact bridge test",
                }
            ]
        },
        config={
            "configurable": {
                "thread_id": THREAD_ID,
            },
            "recursion_limit": 10,
        },
    )

    print("\n" + "=" * 60)
    print(f"MODE: {mode.upper()}")
    print("=" * 60)

    print("\n[Actual Tool Executions]")

    print(json.dumps(
        call_log,
        indent=2,
        ensure_ascii=False,
        default=str,
    ))

    tool_messages = [
        message
        for message in result["messages"]
        if isinstance(message, ToolMessage)
    ]

    print("\n[Graph State ToolMessages]")

    for message in tool_messages:

        print(json.dumps(
            message.model_dump(
                mode="json"
            ),
            ensure_ascii=False,
            indent=2,
        ))

    artifacts = [
        message.artifact
        for message in tool_messages
        if message.artifact is not None
    ]

    content = "\n".join(
        str(message.content)
        for message in tool_messages
    )

    assert CONTENT_MARKER in content, (
        "Tool content was lost"
    )

    assert all(
        item["thread_id"] == THREAD_ID
        for item in call_log
    ), "Thread ID was not propagated"

    if mode == "native":

        assert len(call_log) == 1

        assert artifacts

        assert artifacts[0]["marker"] == (
            ARTIFACT_MARKER
        )

    else:

        assert len(call_log) == 2

        assert {
            item["label"]
            for item in call_log
        } == {"first", "second"}

        assert f"{CONTENT_MARKER}:first" in content
        assert f"{CONTENT_MARKER}:second" in content

    summary = {
        "mode": mode,
        "business_calls": len(call_log),
        "state_tool_messages": [
            message.name
            for message in tool_messages
        ],
        "artifact_count": len(artifacts),
        "artifact_in_content": (
            ARTIFACT_MARKER in content
        ),
        "thread_id_preserved": True,
    }

    print("\n[Summary]")

    print(json.dumps(
        summary,
        indent=2,
    ))

    return summary


async def main():

    native = await run_test("native")

    ptc = await run_test("ptc")

    print("\n" + "=" * 60)
    print("ARTIFACT BRIDGE SUMMARY")
    print("=" * 60)

    print(json.dumps(
        {
            "native": native,
            "ptc": ptc,
        },
        indent=2,
    ))

    print("PTC ARTIFACT BRIDGE TEST FINISHED")


if __name__ == "__main__":

    asyncio.run(main())