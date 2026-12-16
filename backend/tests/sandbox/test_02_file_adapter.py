"""Phase 01.2 - DeepSeek File Adapter Test."""

import asyncio
import json

from langchain_deepseek import ChatDeepSeek

from langchain_core.messages import HumanMessage

from services.deepseek_file_model import (
    ChatDeepSeekWithFiles,
)

from tests.sandbox.test_01_deepseek_files import (
    API_KEY,
    MODEL_NAME,
    create_demo_excel,
    upload_excel,
    delete_remote_file,
)


# ==================================================
# 1. 创建测试消息
# ==================================================

def build_file_message(file_id):

    return HumanMessage(
        content=[
            {
                "type": "file",
                "file_id": file_id,
            },
            {
                "type": "text",
                "text": (
                    "请读取上传的 Excel 中 "
                    "Verification 工作表的 B2 单元格。"
                    "只返回该单元格的完整值。"
                ),
            },
        ]
    )


# ==================================================
# 2. 创建模型
# ==================================================

def build_model(model_class):

    return model_class(
        model=MODEL_NAME,
        api_key=API_KEY,
        timeout=120,
        max_retries=0,
        max_tokens=2048,
    )


# ==================================================
# 3. 检查原始 HTTP Payload
# ==================================================

def test_payload_conversion():

    fake_file_id = "file-api-local-test"

    message = build_file_message(
        fake_file_id
    )

    original_model = build_model(
        ChatDeepSeek
    )

    adapted_model = build_model(
        ChatDeepSeekWithFiles
    )

    original_payload = (
        original_model._get_request_payload(
            [message]
        )
    )

    adapted_payload = (
        adapted_model._get_request_payload(
            [message]
        )
    )

    original_content = (
        original_payload["messages"][0]["content"]
    )

    adapted_content = (
        adapted_payload["messages"][0]["content"]
    )

    print("\n[Original Payload]")

    print(
        json.dumps(
            original_content,
            ensure_ascii=False,
            indent=2,
        )
    )

    print("\n[Adapted Payload]")

    print(
        json.dumps(
            adapted_content,
            ensure_ascii=False,
            indent=2,
        )
    )

    expected = {
        "type": "file",
        "file_id": fake_file_id,
    }

    assert adapted_content[0] == expected

    assert (
        adapted_content[1]
        == original_content[1]
    )

    print("\n[PASS] File payload conversion")


# ==================================================
# 4. 检查普通文本消息是否受到影响
# ==================================================

def test_normal_message():

    model = build_model(
        ChatDeepSeekWithFiles
    )

    payload = model._get_request_payload(
        [
            HumanMessage(
                content="你好"
            )
        ]
    )

    assert (
        payload["messages"][0]["content"]
        == "你好"
    )

    print(
        "[PASS] Normal message preserved"
    )


# ==================================================
# 5. 验证同步文件调用
# ==================================================

def test_sync_invoke(
    model,
    file_id,
    expected_code,
):

    response = model.invoke(
        [build_file_message(file_id)]
    )

    print("\n[Sync Answer]")
    print(response.content)

    print("[Sync Usage]")

    print(
        json.dumps(
            response.usage_metadata,
            ensure_ascii=False,
            indent=2,
        )
    )

    assert (
        isinstance(response.content, str)
        and response.content.strip()
        == expected_code
    )

    print(
        "[PASS] Sync file understanding"
    )


# ==================================================
# 6. 验证异步文件调用
# ==================================================

async def test_async_invoke(
    model,
    file_id,
    expected_code,
):

    response = await model.ainvoke(
        [build_file_message(file_id)]
    )

    print("\n[Async Answer]")
    print(response.content)

    print("[Async Usage]")

    print(
        json.dumps(
            response.usage_metadata,
            ensure_ascii=False,
            indent=2,
        )
    )

    assert (
        isinstance(response.content, str)
        and response.content.strip()
        == expected_code
    )

    print(
        "[PASS] Async file understanding"
    )


# ==================================================
# 7. 验证异步流式调用
# ==================================================

async def test_async_stream(
    model,
    file_id,
    expected_code,
):

    parts = []

    async for chunk in model.astream(
        [build_file_message(file_id)]
    ):

        if isinstance(chunk.content, str):
            parts.append(chunk.content)

    answer = "".join(parts).strip()

    print("\n[Streaming Answer]")
    print(answer)

    assert answer == expected_code

    print(
        "[PASS] Async streaming file understanding"
    )


# ==================================================
# 8. 主流程
# ==================================================

def main():

    print("=" * 60)
    print("AILab DeepSeek File Adapter Test")
    print("=" * 60)

    # 本地测试，不消耗 Token
    test_payload_conversion()

    test_normal_message()

    # 真实 API 测试
    expected_code = create_demo_excel()

    file_id = None

    try:

        file_id = upload_excel()

        model = build_model(
            ChatDeepSeekWithFiles
        )

        test_sync_invoke(
            model,
            file_id,
            expected_code,
        )

        async def run_async_tests():

            await test_async_invoke(
                model,
                file_id,
                expected_code,
            )

            await test_async_stream(
                model,
                file_id,
                expected_code,
            )

        asyncio.run(
            run_async_tests()
        )

        print("\n" + "=" * 60)
        print("ALL FILE ADAPTER TESTS PASSED")
        print("=" * 60)

    finally:

        if file_id:
            delete_remote_file(file_id)


if __name__ == "__main__":
    main()