"""Phase 01 - DeepSeek Files API Test.

测试目标：
1. 上传完整 XLSX。
2. 理解 Excel 文件内容。
3. 生成 Python 处理代码。
4. 验证多轮文件上下文。
5. 记录 Token Usage。
6. 验证 ChatDeepSeek 兼容性。
7. 清理远程文件。

本测试不会执行 LLM 生成的代码。
"""

import os
import json
import time
import uuid

from pathlib import Path

import requests

from dotenv import load_dotenv

from openpyxl import Workbook


# ==================================================
# 1. 基础配置
# ==================================================

load_dotenv(
    r"E:\langchainv1\.env",
    override=False,
)

API_KEY = os.getenv("DEEPSEEK_API_KEY")

if not API_KEY:
    raise RuntimeError(
        "DEEPSEEK_API_KEY is missing."
    )

BASE_URL = "https://api.deepseek.com"

MODEL_NAME = "deepseek-flash"

REQUEST_TIMEOUT = (15, 600)

WORK_DIR = (
    Path(__file__).resolve().parent
    / "_test_output"
)

WORK_DIR.mkdir(
    parents=True,
    exist_ok=True,
)

EXCEL_PATH = WORK_DIR / "sales_demo.xlsx"

HEADERS = {
    "Authorization": f"Bearer {API_KEY}",
}

XLSX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-"
    "officedocument.spreadsheetml.sheet"
)


# ==================================================
# 2. 通用 HTTP 请求
# ==================================================

def request_json(method, path, **kwargs):

    start = time.perf_counter()

    response = requests.request(
        method=method,
        url=f"{BASE_URL}{path}",
        headers=HEADERS,
        timeout=REQUEST_TIMEOUT,
        **kwargs,
    )

    elapsed = time.perf_counter() - start

    print(
        f"\n[HTTP] {method} {path}"
        f" | status={response.status_code}"
        f" | elapsed={elapsed:.2f}s"
    )

    if not response.ok:

        print(
            "[ERROR]",
            response.text[:2000],
        )

        response.raise_for_status()

    return response.json()


# ==================================================
# 3. 生成测试工作簿
# ==================================================

def create_demo_excel():

    verification_code = (
        "AILAB-"
        + uuid.uuid4().hex[:12].upper()
    )

    wb = Workbook()

    ws = wb.active

    ws.title = "Sales_Data"

    ws.append([
        "Department",
        "Product",
        "Quantity",
        "Price",
    ])

    rows = [
        ["Sales", "A", 10, 100],
        ["Sales", "B", 20, 50],
        ["R&D", "C", 5, 300],
        ["R&D", "D", 8, 200],
        ["Marketing", "E", 12, 80],
    ]

    for row in rows:
        ws.append(row)

    verify = wb.create_sheet(
        "Verification"
    )

    verify.append([
        "Field",
        "Value",
    ])

    verify.append([
        "Verification Code",
        verification_code,
    ])

    verify.append([
        "Purpose",
        "Files API Test",
    ])

    wb.save(EXCEL_PATH)

    wb.close()

    print("\n[Local Excel]")

    print("Path:", EXCEL_PATH)

    print(
        "Size:",
        EXCEL_PATH.stat().st_size,
        "bytes",
    )

    print(
        "Expected verification:",
        verification_code,
    )

    return verification_code


# ==================================================
# 4. 上传完整 Excel
# ==================================================

def upload_excel():

    with EXCEL_PATH.open("rb") as f:

        result = request_json(

            "POST",

            "/files",

            # purpose 在文件字段之前提交
            data={
                "purpose": "user_data",

                "expires_after[anchor]":
                    "created_at",

                "expires_after[seconds]":
                    "3600",
            },

            files={
                "file": (
                    EXCEL_PATH.name,
                    f,
                    XLSX_MEDIA_TYPE,
                )
            },

        )

    print("\n[Uploaded File]")

    print(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2,
        )
    )

    file_id = result.get("id")

    if not file_id:
        raise RuntimeError(
            "Missing file_id."
        )

    return file_id


# ==================================================
# 5. 调用 DeepSeek Chat Completions
# ==================================================

def chat(messages):

    return request_json(

        "POST",

        "/chat/completions",

        json={
            "model": MODEL_NAME,

            "messages": messages,

            "stream": False,

            "max_tokens": 4096,
        },

    )


# ==================================================
# 6. Token 使用情况
# ==================================================

def print_usage(label, response):

    usage = response.get(
        "usage",
        {},
    )

    print(f"\n[{label} Usage]")

    print(
        json.dumps(
            usage,
            ensure_ascii=False,
            indent=2,
        )
    )

    input_tokens = usage.get(
        "prompt_tokens",
        0,
    )

    cache_read = usage.get(
        "prompt_cache_hit_tokens"
    )

    print("Input Tokens:", input_tokens)

    print(
        "Output Tokens:",
        usage.get("completion_tokens", 0),
    )

    print(
        "Total Tokens:",
        usage.get("total_tokens", 0),
    )

    if (
        input_tokens > 0
        and isinstance(cache_read, int)
    ):

        print(
            "Cache Hit Rate:",
            f"{cache_read / input_tokens:.2%}",
        )


# ==================================================
# 7. 第一轮：文件理解 + 代码生成
# ==================================================

def test_file_understanding(file_id):

    prompt = """
请读取我上传的完整 Excel 工作簿。

首先告诉我：

1. 工作簿包含哪些工作表。
2. Sales_Data 工作表的数据列名。
3. Sales_Data 工作表中的有效数据行数。
4. 各部门销售额及总销售额。

销售额 = Quantity * Price。

然后生成一段完整的 Python 代码，
使用 openpyxl 完成以下操作：

1. 读取 /input/sales_demo.xlsx。
2. 在 Sales_Data 中新增 Revenue 列。
3. 计算每条记录的销售额。
4. 新建 Department_Summary 工作表。
5. 按部门汇总销售额。
6. 创建部门销售额柱状图。
7. 保留原有工作表及原始数据。
8. 保存为 /output/sales_processed.xlsx。
9. 重新打开输出文件进行基本校验。

当前只需要生成代码，不要声称已经执行。

Verification 工作表中的验证码暂时不要输出。
"""

    messages = [

        {
            "role": "user",

            "content": [

                {
                    "type": "file",
                    "file_id": file_id,
                },

                {
                    "type": "text",
                    "text": prompt,
                },

            ],
        }

    ]

    response = chat(messages)

    choice = response["choices"][0]

    answer = (
        choice["message"].get("content")
        or ""
    )

    print("\n[Round 1 Answer]\n")

    print(answer)

    print_usage("Round 1", response)

    print(
        "Finish reason:",
        choice.get("finish_reason"),
    )

    # 保存完整回答，包括模型生成的代码
    (WORK_DIR / "round_01_answer.md").write_text(
        answer,
        encoding="utf-8",
    )

    # 保留完整原始 API 响应，便于分析 Usage
    (WORK_DIR / "round_01_response.json").write_text(

        json.dumps(
            response,
            ensure_ascii=False,
            indent=2,
        ),

        encoding="utf-8",

    )

    # 不执行模型生成的代码
    return messages, answer


# ==================================================
# 8. 第二轮：验证历史文件上下文
# ==================================================

def test_file_followup(
    messages,
    first_answer,
    expected_code,
):

    history = [

        *messages,

        {
            "role": "assistant",
            "content": first_answer,
        },

        {
            "role": "user",

            "content": (
                "请读取之前上传的 Excel 中 "
                "Verification 工作表的 B2 单元格。"
                "只返回该单元格的完整值，"
                "不要添加解释。"
            ),
        },

    ]

    response = chat(history)

    answer = (
        response["choices"][0]["message"]
        .get("content")
        or ""
    ).strip()

    print("\n[Round 2 Answer]")

    print(answer)

    print(
        "Expected:",
        expected_code,
    )

    passed = answer == expected_code

    print(
        "[PASS]" if passed else "[FAIL]",
        "Historical file context",
    )

    print_usage("Round 2", response)

    (WORK_DIR / "round_02_response.json").write_text(

        json.dumps(
            response,
            ensure_ascii=False,
            indent=2,
        ),

        encoding="utf-8",

    )

    return passed


# ==================================================
# 9. ChatDeepSeek 文件兼容性测试
# ==================================================

def test_langchain_compatibility(
    file_id,
    expected_code,
):

    from langchain_deepseek import (
        ChatDeepSeek,
    )

    from langchain_core.messages import (
        HumanMessage,
    )

    model = ChatDeepSeek(
        model=MODEL_NAME,
        api_key=API_KEY,
        timeout=600,
        max_retries=0,
    )

    message = HumanMessage(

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
                    "只返回完整验证码。"
                ),
            },

        ]

    )

    response = model.invoke([message])

    print("\n[ChatDeepSeek Answer]")

    print(response.content)

    print("\n[ChatDeepSeek Usage]")

    print(
        json.dumps(
            response.usage_metadata,
            ensure_ascii=False,
            indent=2,
        )
    )

    passed = (
        isinstance(response.content, str)
        and response.content.strip()
        == expected_code
    )

    print(
        "[PASS]" if passed else "[FAIL]",
        "ChatDeepSeek file input",
    )

    return passed


# ==================================================
# 10. 删除远程测试文件
# ==================================================

def delete_remote_file(file_id):

    result = request_json(

        "DELETE",

        f"/files/{file_id}",

    )

    print("\n[Remote File Cleanup]")

    print(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2,
        )
    )


# ==================================================
# 11. 主测试流程
# ==================================================

def main():

    print("=" * 60)

    print("AILab - DeepSeek Files API Test")

    print("=" * 60)

    expected_code = create_demo_excel()

    file_id = None

    followup_passed = False

    langchain_passed = False

    try:

        # Test 01: 上传文件
        file_id = upload_excel()

        print(
            "\n[PASS] Excel upload:",
            file_id,
        )

        # Test 02-03: 文件理解和代码生成
        messages, first_answer = (
            test_file_understanding(
                file_id
            )
        )

        # Test 04-05: 多轮文件上下文和 Usage
        followup_passed = test_file_followup(

            messages,

            first_answer,

            expected_code,

        )

        # Test 06: ChatDeepSeek 兼容性
        try:

            langchain_passed = (
                test_langchain_compatibility(

                    file_id,

                    expected_code,

                )
            )

        except Exception as exc:

            print(
                "\n[FAIL] "
                "ChatDeepSeek file compatibility"
            )

            print(
                type(exc).__name__,
                str(exc)[:2000],
            )

        print("\n" + "=" * 60)

        print("Test Summary")

        print("=" * 60)

        print(
            "Excel Upload:",
            bool(file_id),
        )

        print(
            "Historical File Context:",
            followup_passed,
        )

        print(
            "ChatDeepSeek Compatibility:",
            langchain_passed,
        )

        print(
            "Local Test Output:",
            WORK_DIR,
        )

    finally:

        # Test 07: 即使测试失败也尝试清理
        if file_id:

            try:
                delete_remote_file(file_id)

            except Exception as exc:

                print(
                    "[WARNING] Remote cleanup failed:",
                    type(exc).__name__,
                    str(exc)[:1000],
                )

                print(
                    "The uploaded file was configured "
                    "to expire after one hour."
                )


if __name__ == "__main__":
    main()