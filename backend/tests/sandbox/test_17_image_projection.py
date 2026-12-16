
"""Phase 09F - Multimodal image projection test."""

import base64
import io
import json

from pathlib import Path

from PIL import Image

from langchain_core.messages import (
    HumanMessage,
    AIMessage,
    ToolMessage,
)

from services.deepseek_files import MODEL_NAME

from services.deepseek_file_model import (
    ChatDeepSeekWithFiles,
)

from services.multimodal_projection import (
    TaskImageRegistry,
)


# ==================================================
# 1. Mock Files API
# ==================================================

class MockFilesClient:

    def __init__(self):

        self.uploaded = []
        self.deleted = []

    def upload_file(self, filename, content):

        file_id = (
            f"file-api-mock-{len(self.uploaded) + 1}"
        )

        self.uploaded.append(
            (filename, content, file_id)
        )

        return file_id

    def delete_file(self, file_id):

        self.deleted.append(file_id)


def passthrough(filename, content):

    return filename, content


# ==================================================
# 2. Build image messages
# ==================================================

def make_tool_message(image_bytes, call_id):

    encoded = base64.b64encode(
        image_bytes
    ).decode("ascii")

    return ToolMessage(
        name="read_file",
        tool_call_id=call_id,
        content=[
            {
                "type": "text",
                "text": "Image read successfully",
            },
            {
                "type": "image",
                "base64": encoded,
                "mime_type": "image/png",
            },
        ],
    )


# ==================================================
# 3. Main test
# ==================================================

def main():

    print("=" * 60)
    print("AILab - Image Projection Test")
    print("=" * 60)

    original = Path(
        "training_loss.png"
    ).read_bytes()

    client = MockFilesClient()

    registry = TaskImageRegistry(
        files_client=client,
        prepare_file=passthrough,
    )

    model = ChatDeepSeekWithFiles(
        model=MODEL_NAME,
        api_key="sk-local-test",
        max_retries=0,
    )

    try:

        # ----------------------------------------------
        # A. Reuse original user file
        # ----------------------------------------------

        source_id = "file-api-original-source"

        registry.seed_source(
            "training_loss.png",
            original,
            source_id,
        )

        tool = make_tool_message(
            original,
            "call_001",
        )

        projected = registry.project_messages(
            [tool]
        )[0]

        assert projected.content[1] == {
            "type": "file",
            "file_id": source_id,
        }

        assert len(client.uploaded) == 0

        print("[PASS] Original source reused")

        # ----------------------------------------------
        # B. Original state is preserved
        # ----------------------------------------------

        assert tool.content[1]["type"] == "image"

        assert "base64" in tool.content[1]

        assert projected.tool_call_id == (
            tool.tool_call_id
        )

        assert projected.content[0] == (
            tool.content[0]
        )

        print("[PASS] Original ToolMessage preserved")
        print("[PASS] Tool call ID preserved")
        print("[PASS] Text content preserved")

        # ----------------------------------------------
        # C. New generated image
        # ----------------------------------------------

        buffer = io.BytesIO()

        Image.new(
            "RGB",
            (200, 100),
            "red",
        ).save(
            buffer,
            format="PNG",
        )

        generated = buffer.getvalue()

        tool_a = make_tool_message(
            generated,
            "call_002",
        )

        tool_b = make_tool_message(
            generated,
            "call_003",
        )

        result_a = registry.project_messages(
            [tool_a]
        )[0]

        result_b = registry.project_messages(
            [tool_b]
        )[0]

        assert len(client.uploaded) == 1

        assert (
            result_a.content[1]["file_id"]
            == result_b.content[1]["file_id"]
        )

        print("[PASS] New image uploaded")
        print("[PASS] Duplicate upload avoided")

        # ----------------------------------------------
        # D. Inspect final API payload
        # ----------------------------------------------

        human = HumanMessage(
            content=[
                {
                    "type": "file",
                    "file_id": source_id,
                },
                {
                    "type": "text",
                    "text": "请分析这张图片。",
                },
            ]
        )

        assistant = AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "read_file",
                    "args": {
                        "file_path": (
                            "/input/training_loss.png"
                        ),
                    },
                    "id": "call_001",
                    "type": "tool_call",
                },
            ],
        )

        payload = model._get_request_payload(
            [
                human,
                assistant,
                projected,
            ]
        )

        tool_payload = next(
            message
            for message in payload["messages"]
            if message.get("role") == "tool"
        )

        assert isinstance(
            tool_payload["content"],
            list,
        )

        assert tool_payload["tool_call_id"] == (
            "call_001"
        )

        assert tool_payload["content"][1] == {
            "type": "file",
            "file_id": source_id,
        }

        serialized = json.dumps(
            payload,
            ensure_ascii=False,
        )

        encoded = tool.content[1]["base64"]

        assert encoded not in serialized

        print("[PASS] Native tool file block")
        print("[PASS] Base64 absent from payload")

        print(
            "[Projected ToolMessage]",
            json.dumps(
                tool_payload,
                ensure_ascii=False,
                indent=2,
            ),
        )

        print(
            "[Payload bytes]",
            len(serialized.encode("utf-8")),
        )

        # ----------------------------------------------
        # E. Prevent accidental raw image serialization
        # ----------------------------------------------

        try:

            model._get_request_payload(
                [
                    human,
                    assistant,
                    tool,
                ]
            )

        except ValueError as exc:

            assert "Unprojected tool image" in str(exc)

            print("[PASS] Raw image rejected")

        else:

            raise AssertionError(
                "Raw image was not rejected"
            )

    finally:

        registry.close()

    # ----------------------------------------------
    # F. Remote lifecycle
    # ----------------------------------------------

    assert client.deleted == [
        "file-api-mock-1"
    ]

    registry.close()

    assert len(client.deleted) == 1

    print("[PASS] Remote tool image cleaned up")
    print("[PASS] Source cleanup ownership preserved")
    print("[PASS] Cleanup is idempotent")

    print("\n" + "=" * 60)
    print("ALL IMAGE PROJECTION TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    main()