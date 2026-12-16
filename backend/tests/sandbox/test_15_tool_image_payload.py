
"""Phase 09F - Inspect multimodal tool message payload."""

import base64
import json

from pathlib import Path

from langchain_core.messages import (
    HumanMessage,
    AIMessage,
    ToolMessage,
)

from services.deepseek_files import MODEL_NAME

from services.deepseek_file_model import (
    ChatDeepSeekWithFiles,
)


# ==================================================
# 1. Load test image
# ==================================================

image_path = Path("training_loss.png")

image_bytes = image_path.read_bytes()

image_base64 = base64.b64encode(
    image_bytes
).decode("ascii")

print("[Image bytes]", len(image_bytes))
print("[Base64 chars]", len(image_base64))


# ==================================================
# 2. Build model
# ==================================================

# Only inspect local payload serialization.
# No HTTP request will be made.

model = ChatDeepSeekWithFiles(
    model=MODEL_NAME,
    api_key="sk-local-payload-test",
    max_retries=0,
)


# ==================================================
# 3. Normal user file message
# ==================================================

human = HumanMessage(
    content=[
        {
            "type": "file",
            "file_id": "file-api-local-test",
        },
        {
            "type": "text",
            "text": "请分析这张图片。",
        },
    ]
)


# ==================================================
# 4. Simulate an image tool call
# ==================================================

ai = AIMessage(
    content="",
    tool_calls=[
        {
            "name": "read_file",
            "args": {
                "file_path": "/input/training_loss.png",
            },
            "id": "call_image_test",
            "type": "tool_call",
        },
    ],
)


# ==================================================
# 5. Simulate actual read_file result
# ==================================================

tool = ToolMessage(
    name="read_file",
    tool_call_id="call_image_test",
    content=[
        {
            "type": "image",
            "base64": image_base64,
            "mime_type": "image/png",
        },
    ],
)


# ==================================================
# 6. Inspect payload without printing Base64
# ==================================================

def inspect_payload(title, messages):

    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)

    payload = model._get_request_payload(
        messages
    )

    for index, message in enumerate(
        payload["messages"]
    ):

        role = message.get("role")
        content = message.get("content")

        print(f"\n[Message {index}] role={role}")
        print(
            "Content Python type:",
            type(content).__name__,
        )

        if isinstance(content, str):

            print("Text length:", len(content))

            print(
                "Contains image Base64:",
                image_base64[:80] in content,
            )

            if image_base64[:80] not in content:
                print("Text preview:", content[:200])

        elif isinstance(content, list):

            for block in content:

                if not isinstance(block, dict):
                    print("Block type:", type(block))
                    continue

                serialized = json.dumps(
                    block,
                    ensure_ascii=False,
                )

                print("Block type:", block.get("type"))
                print("Block keys:", list(block.keys()))
                print("Block length:", len(serialized))

                print(
                    "Contains image Base64:",
                    image_base64[:80] in serialized,
                )

                if block.get("type") == "file":
                    print("File block:", block)

        serialized = json.dumps(
            message,
            ensure_ascii=False,
        )

        print(
            "Serialized message bytes:",
            len(serialized.encode("utf-8")),
        )

    print(
        "\n[Total payload bytes]",
        len(
            json.dumps(
                payload,
                ensure_ascii=False,
            ).encode("utf-8")
        ),
    )


# ==================================================
# 7. Compare two request types
# ==================================================

inspect_payload(
    "TEST A - Normal user file input",
    [human],
)

inspect_payload(
    "TEST B - Image returned by tool",
    [human, ai, tool],
)

print("\nPAYLOAD INSPECTION COMPLETED")