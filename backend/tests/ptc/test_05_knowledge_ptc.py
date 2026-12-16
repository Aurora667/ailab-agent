"""Test Knowledge Agent PTC citation preservation."""

import asyncio
import json

from types import SimpleNamespace
from unittest.mock import patch

from langchain_core.messages import (
    AIMessage,
    ToolMessage,
)

from langchain_core.language_models.fake_chat_models import (
    FakeMessagesListChatModel,
)

from agents.knowledge_agent import (
    build_knowledge_agent,
    build_knowledge_result,
    collect_citations,
)

from ptc.artifact_bridge import (
    PTC_ARTIFACT_TYPE,
)


CITATION_IDS = {
    "alpha": "Saaaaaaaaaaaa_1",
    "beta": "Sbbbbbbbbbbbb_1",
}


# ==================================================
# 1. Deterministic test model
# ==================================================

class ProbeModel(FakeMessagesListChatModel):

    def bind_tools(self, tools, **kwargs):

        return self


# ==================================================
# 2. Mock the retrieval service
# ==================================================

def mock_search(query: str):

    citation_id = CITATION_IDS[query]

    evidence = {
        "citation_id": citation_id,
        "title": f"Document {query}",
        "section": "Section 1",
        "quote": f"Trusted evidence for {query}",
    }

    context = json.dumps(
        [
            {
                "source_id": citation_id,
                "document": evidence["title"],
                "section": evidence["section"],
                "content": evidence["quote"],
            }
        ],
        ensure_ascii=False,
    )

    return SimpleNamespace(
        search_id=query,
        query=query,
        context=context,
        citations={
            citation_id: evidence,
        },
        retrieval_ms=10.0,
    )


# ==================================================
# 3. Build deterministic PTC request
# ==================================================

def build_test_model():

    return ProbeModel(
        responses=[

            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "run_code",
                        "args": {
                            "code": """
const first = await tools.searchKnowledge({
    query: "alpha"
});

const second = await tools.searchKnowledge({
    query: "beta"
});

({first, second});
"""
                        },
                        "id": "knowledge_ptc_001",
                        "type": "tool_call",
                    }
                ],
            ),

            AIMessage(
                content=(
                    "Alpha evidence "
                    "[[Saaaaaaaaaaaa_1]]. "
                    "Beta evidence "
                    "[[Sbbbbbbbbbbbb_1]]."
                )
            ),

        ]
    )


# ==================================================
# 4. Run test
# ==================================================

async def main():

    agent = build_knowledge_agent(
        build_test_model()
    )

    with patch(
        "tools.rag_tools.run_knowledge_search",
        side_effect=mock_search,
    ) as mocked:

        result = await agent.ainvoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": "Compare alpha and beta.",
                    }
                ]
            },
            config={
                "configurable": {
                    "thread_id": "knowledge-ptc-test",
                },
                "recursion_limit": 10,
            },
        )

        assert mocked.call_count == 2

    messages = result["messages"]

    # ==============================================
    # 5. Validate PTC tool message
    # ==============================================

    ptc_messages = [

        message

        for message in messages

        if isinstance(message, ToolMessage)

        and message.name == "run_code"

    ]

    assert len(ptc_messages) == 1

    ptc_message = ptc_messages[0]

    assert ptc_message.status == "success", (
        ptc_message.content
    )

    envelope = ptc_message.artifact

    assert isinstance(envelope, dict)

    assert envelope["type"] == PTC_ARTIFACT_TYPE

    assert len(envelope["entries"]) == 2

    print("[PASS] Two searches in one run_code")

    print("[PASS] PTC artifact envelope captured")

    # ==============================================
    # 6. Validate citation collection
    # ==============================================

    collected = collect_citations(messages)

    expected_ids = set(
        CITATION_IDS.values()
    )

    assert set(
        collected["citations"]
    ) == expected_ids

    assert set(
        collected["search_ids"]
    ) == {"alpha", "beta"}

    assert collected["retrieval_ms"] == 20.0

    print("[PASS] Both retrieval citations preserved")

    # ==============================================
    # 7. Validate final knowledge result
    # ==============================================

    content, artifact = build_knowledge_result(
        question="Compare alpha and beta.",
        messages=messages,
    )

    assert artifact["type"] == (
        "ailab_knowledge_citations"
    )

    assert set(
        artifact["citations"]
    ) == expected_ids

    print("[PASS] Final citation artifact validated")

    # ==============================================
    # 8. Reject fabricated citation
    # ==============================================

    forged_messages = [

        *messages[:-1],

        AIMessage(
            content="Fake evidence [[Scccccccccccc_1]]"
        ),

    ]

    _, forged_artifact = build_knowledge_result(
        question="Forged citation test",
        messages=forged_messages,
    )

    assert forged_artifact["citations"] == {}

    print("[PASS] Fabricated citation rejected")

    print()

    print("SUCCESS: Knowledge PTC test passed.")


if __name__ == "__main__":

    asyncio.run(main())