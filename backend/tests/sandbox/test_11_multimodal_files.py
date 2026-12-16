
"""Phase 09A - DeepSeek Multimodal Files API Test."""

import io
import re
import secrets

from PIL import Image, ImageDraw, ImageFont
from openpyxl import Workbook

from langchain_core.messages import HumanMessage

from services.deepseek_files import (
    DeepSeekFilesClient,
    get_deepseek_api_key,
    MODEL_NAME,
)

from services.deepseek_file_model import (
    ChatDeepSeekWithFiles,
)


# ==================================================
# 1. 生成随机验证码
# ==================================================

def make_code():
    return str(100000 + secrets.randbelow(900000))


# ==================================================
# 2. 创建测试图片
# ==================================================

def make_image(code):

    image = Image.new(
        "RGB",
        (160, 60),
        color="white",
    )

    draw = ImageDraw.Draw(image)

    font = ImageFont.load_default()

    draw.text(
        (80, 30),
        code,
        font=font,
        fill="black",
        anchor="mm",
    )

    # 放大图片，便于模型识别
    image = image.resize(
        (960, 360),
        Image.Resampling.NEAREST,
    )

    buffer = io.BytesIO()

    image.save(buffer, format="PNG")

    return buffer.getvalue()


# ==================================================
# 3. 创建测试 Excel
# ==================================================

def make_excel(code):

    workbook = Workbook()

    sheet = workbook.active
    sheet.title = "Verification"

    sheet.append(["Name", "Verification Code"])
    sheet.append(["AILab", code])

    buffer = io.BytesIO()

    workbook.save(buffer)
    workbook.close()

    return buffer.getvalue()


# ==================================================
# 4. 创建测试 CSV
# ==================================================

def make_csv(code):

    return (
        "name,verification_code\n"
        f"AILab,{code}\n"
    ).encode("utf-8")


# ==================================================
# 5. 构建模型
# ==================================================

def build_model():

    return ChatDeepSeekWithFiles(
        model=MODEL_NAME,
        api_key=get_deepseek_api_key(),
        timeout=120,
        max_retries=0,
        max_tokens=4096,
    )


# ==================================================
# 6. 通用文件理解测试
# ==================================================

def test_file(
    client,
    model,
    filename,
    content,
    expected,
    question,
):

    print("\n" + "-" * 60)

    print("[File]", filename)
    print("[Size]", len(content), "bytes")
    print("[Expected]", expected)

    remote_file_id = None

    try:

        # 1. 上传文件
        remote_file_id = client.upload_file(
            filename,
            content,
        )

        print("[Upload PASS]", remote_file_id)

        # 2. 构建模型文件消息
        message = HumanMessage(
            content=[
                {
                    "type": "file",
                    "file_id": remote_file_id,
                },
                {
                    "type": "text",
                    "text": question,
                },
            ]
        )

        # 3. 真实调用 DeepSeek
        response = model.invoke([message])

        answer = str(response.content).strip()

        print("[Model Answer]", answer)

        # 4. 验证模型是否正确理解文件
        actual_codes = re.findall(
            r"(?<!\d)\d{6}(?!\d)",
            answer,
        )

        assert actual_codes == [expected], (
            f"Expected {expected}, "
            f"got {actual_codes}"
        )

        print("[Understanding PASS]", filename)

        # 5. 输出 Token 消耗
        print(
            "[Token Usage]",
            response.usage_metadata,
        )

    finally:

        # 6. 无论测试成功还是失败，都清理远程文件
        if remote_file_id:

            client.delete_file(remote_file_id)

            print("[Cleanup PASS]")


# ==================================================
# 7. 测试入口
# ==================================================

def main():

    print("=" * 60)
    print("AILab - Multimodal Files API Test")
    print("=" * 60)

    client = DeepSeekFilesClient()
    model = build_model()

    print("[Model]", MODEL_NAME)

    # 每个文件使用不同的随机验证码
    image_code = make_code()
    excel_code = make_code()
    csv_code = make_code()

    # Test 1: 原生图像理解
    test_file(
        client,
        model,
        filename="vision_test.png",
        content=make_image(image_code),
        expected=image_code,
        question=(
            "请识别图片中的六位数字，"
            "只返回这六位数字，不要解释。"
        ),
    )

    # Test 2: Excel 回归测试
    test_file(
        client,
        model,
        filename="excel_test.xlsx",
        content=make_excel(excel_code),
        expected=excel_code,
        question=(
            "读取 Excel 中的 Verification Code，"
            "只返回六位数字，不要解释。"
        ),
    )

    # Test 3: CSV 文件理解
    test_file(
        client,
        model,
        filename="csv_test.csv",
        content=make_csv(csv_code),
        expected=csv_code,
        question=(
            "读取 CSV 中的 verification_code，"
            "只返回六位数字，不要解释。"
        ),
    )

    print("\n" + "=" * 60)
    print("ALL MULTIMODAL FILES API TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    main()