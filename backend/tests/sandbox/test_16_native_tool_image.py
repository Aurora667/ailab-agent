
"""Phase 09F - Native multimodal tool result test."""

import io
import re
import base64
import secrets
import copy

import httpx

from PIL import Image, ImageDraw, ImageFont

from services.deepseek_files import (
    DeepSeekFilesClient,
    get_deepseek_api_key,
    MODEL_NAME,
)


# ==================================================
# 1. Generate a random verification image
# ==================================================

def make_image(code):

    image = Image.new(
        "RGB",
        (160, 60),
        color="white",
    )

    draw = ImageDraw.Draw(image)

    draw.text(
        (80, 30),
        code,
        font=ImageFont.load_default(),
        fill="black",
        anchor="mm",
    )

    image = image.resize(
        (960, 360),
        Image.Resampling.NEAREST,
    )

    buffer = io.BytesIO()

    image.save(buffer, format="PNG")

    return buffer.getvalue()


# ==================================================
# 2. Tool schema
# ==================================================

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_image",
            "description": (
                "读取测试图片并返回真实图片内容"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {
                        "type": "string",
                    },
                },
                "required": ["filename"],
            },
        },
    }
]


# ==================================================
# 3. Raw DeepSeek API request
# ==================================================

def complete(client, messages, tool_choice):

    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "tools": TOOLS,
        "tool_choice": tool_choice,
        "thinking": {
            "type": "disabled",
        },
        "stream": False,
        "max_tokens": 1024,
    }

    response = client.post(
        "/v1/chat/completions",
        json=payload,
    )

    print("[HTTP Status]", response.status_code)

    if response.is_error:

        try:
            error = response.json().get("error", {})

            print(
                "[Error Type]",
                error.get("type"),
            )
            print(
                "[Error Code]",
                error.get("code"),
            )

        except ValueError:
            pass

        response.raise_for_status()

    return response.json()


# ==================================================
# 4. Obtain a real assistant tool call
# ==================================================

def prepare_history(client):

    messages = [
        {
            "role": "user",
            "content": (
                "请调用 read_image 读取 test.png，"
                "识别图片中的六位数字。"
                "得到图片后只返回六位数字。"
            ),
        }
    ]

    result = complete(
        client,
        messages,
        tool_choice={
            "type": "function",
            "function": {
                "name": "read_image",
            },
        },
    )

    message = result["choices"][0]["message"]

    calls = message.get("tool_calls", [])

    assert len(calls) == 1

    call = calls[0]

    assert call["function"]["name"] == "read_image"

    assistant = {
        "role": "assistant",
        "content": message.get("content"),
        "tool_calls": calls,
    }

    if message.get("reasoning_content") is not None:
        assistant["reasoning_content"] = (
            message["reasoning_content"]
        )

    messages.append(assistant)

    print("[PASS] Real assistant tool call")
    print("[Tool Call ID]", call["id"])

    return messages, call["id"]


# ==================================================
# 5. Test native tool image content
# ==================================================

def test_image(
    client,
    history,
    tool_call_id,
    image_block,
    expected,
    title,
):

    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)

    messages = copy.deepcopy(history)

    messages.append({
        "role": "tool",
        "tool_call_id": tool_call_id,
        "content": [
            {
                "type": "text",
                "text": "以下是工具读取的真实图片。",
            },
            image_block,
        ],
    })

    result = complete(
        client,
        messages,
        tool_choice="none",
    )

    answer = (
        result["choices"][0]["message"]["content"]
        or ""
    ).strip()

    usage = result.get("usage", {})

    print("[Expected]", expected)
    print("[Model Answer]", answer)

    print(
        "[Input Tokens]",
        usage.get("prompt_tokens"),
    )

    print(
        "[Output Tokens]",
        usage.get("completion_tokens"),
    )

    actual = re.findall(
        r"(?<!\d)\d{6}(?!\d)",
        answer,
    )

    assert actual == [expected], (
        f"Expected {expected}, got {actual}"
    )

    print("[PASS] Native tool image understood")


# ==================================================
# 6. Main
# ==================================================

def main():

    print("=" * 60)
    print("AILab - Native Tool Image API Test")
    print("=" * 60)

    expected = str(
        100000 + secrets.randbelow(900000)
    )

    image_bytes = make_image(expected)

    print("[Model]", MODEL_NAME)
    print("[Image bytes]", len(image_bytes))

    files_client = DeepSeekFilesClient()

    remote_file_id = None

    try:

        remote_file_id = files_client.upload_file(
            "test.png",
            image_bytes,
        )

        print("[PASS] Image uploaded")
        print("[Remote File ID]", remote_file_id)

        with httpx.Client(
            base_url="https://api.deepseek.com",
            headers={
                "Authorization": (
                    f"Bearer {get_deepseek_api_key()}"
                ),
            },
            timeout=120,
        ) as client:

            history, tool_call_id = (
                prepare_history(client)
            )

            results = {}

            # Test A: File ID
            try:

                test_image(
                    client,
                    history,
                    tool_call_id,
                    image_block={
                        "type": "file",
                        "file_id": remote_file_id,
                    },
                    expected=expected,
                    title="TEST A - Tool File ID",
                )

                results["file_id"] = True

            except Exception as exc:

                results["file_id"] = False

                print(
                    "[FAIL] File ID:",
                    type(exc).__name__,
                )

            # Test B: Native Base64 Data URL
            try:

                encoded = base64.b64encode(
                    image_bytes
                ).decode("ascii")

                test_image(
                    client,
                    history,
                    tool_call_id,
                    image_block={
                        "type": "image_url",
                        "image_url": {
                            "url": (
                                "data:image/png;base64,"
                                + encoded
                            ),
                        },
                    },
                    expected=expected,
                    title="TEST B - Tool Image URL",
                )

                results["image_url"] = True

            except Exception as exc:

                results["image_url"] = False

                print(
                    "[FAIL] Image URL:",
                    type(exc).__name__,
                )

        print("\n[Test Summary]", results)

        assert all(results.values()), (
            "Some native image tests failed"
        )

        print(
            "ALL NATIVE TOOL IMAGE TESTS PASSED"
        )

    finally:

        if remote_file_id:

            files_client.delete_file(
                remote_file_id
            )

            print("[PASS] Remote file cleaned up")


if __name__ == "__main__":
    main()