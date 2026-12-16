
"""Phase 09F - Real Workspace image projection test."""

import io
import re
import uuid
import logging
import tempfile

from PIL import Image

from settings import create_observability

from file_manager.storage import WorkspaceFileStore

from file_manager.schemas import (
    FileReference,
    WorkspaceTaskRequest,
)

from services.workspace_task_service import (
    WorkspaceTaskService,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)


# ==================================================
# 1. Prepare a blank source image
# ==================================================

def make_source():

    buffer = io.BytesIO()

    Image.new(
        "RGB",
        (200, 100),
        "white",
    ).save(
        buffer,
        format="PNG",
    )

    return buffer.getvalue()


# ==================================================
# 2. Force real image generation and visual reading
# ==================================================

TASK = """
这是一次 Workspace 多模态工具集成测试。

请严格完成以下操作：

1. 使用 execute 执行下面的 Python 代码。
2. 使用 read_file 读取 /workspace/probe.png。
3. 根据 read_file 返回的视觉内容识别六位数字。
4. 最终只返回识别到的六位数字。

不要读取 expected.txt。
不要通过 execute、OCR 或其他方式获取数字。
不要打印随机数字。
不要生成 /output/ 下的文件。

执行代码：

import secrets
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

code = str(100000 + secrets.randbelow(900000))

image = Image.new("RGB", (160, 60), "white")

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

# Add noise below the number to increase image size.
# The number itself remains clear.
noise = Image.effect_noise(
    (960, 120), 40
).convert("RGB")

image.paste(noise, (0, 240))

image.save("/workspace/probe.png")

Path("/workspace/expected.txt").write_text(
    code,
    encoding="utf-8",
)

print("Image generated: /workspace/probe.png")

执行完毕后，必须通过 read_file 观察图片。
"""


# ==================================================
# 3. Run real Workspace Agent
# ==================================================

def main():

    print("=" * 60)
    print("AILab - Real Workspace Image Projection Test")
    print("=" * 60)

    user_id = "local-demo"
    thread_id = uuid.uuid4().hex

    # Capture projection logs for independent checks.
    log_buffer = io.StringIO()

    log_handler = logging.StreamHandler(
        log_buffer
    )

    projection_logger = logging.getLogger(
        "services.multimodal_projection"
    )

    projection_logger.setLevel(logging.INFO)
    projection_logger.addHandler(log_handler)

    langfuse, handler = create_observability()

    try:

        with tempfile.TemporaryDirectory() as temp_dir:

            store = WorkspaceFileStore(
                root=temp_dir
            )

            service = WorkspaceTaskService(
                store=store
            )

            original = make_source()

            metadata = store.save_upload(
                user_id,
                thread_id,
                "source.png",
                original,
            )

            print("[PASS] Source image uploaded")

            request = WorkspaceTaskRequest(
                task=TASK,
                source=FileReference(
                    kind="upload",
                    file_id=metadata["file_id"],
                ),
                mode="analysis",
            )

            result = service.run(
                user_id=user_id,
                thread_id=thread_id,
                request=request,
                agent_config={
                    "callbacks": [handler],
                    "run_name": (
                        "workspace-image-projection-test"
                    ),
                    "tags": [
                        "phase09f",
                        "image-projection",
                        "integration-test",
                    ],
                },
            )

            print(
                "[Langfuse Trace ID]",
                handler.last_trace_id,
            )

            print(
                "[Agent Answer]",
                result.content,
            )

            # ------------------------------------------
            # 4. Independently read expected answer
            # ------------------------------------------

            manifest = store.get_manifest(
                user_id,
                thread_id,
                result.task_id,
            )

            expected_file = next(
                item
                for item in manifest["files"]
                if item["kind"] == "snapshot"
                and item["virtual_path"]
                == "/workspace/expected.txt"
            )

            _, expected_bytes = store.read_snapshot(
                user_id,
                thread_id,
                result.task_id,
                expected_file["file_id"],
            )

            expected = expected_bytes.decode(
                "utf-8"
            ).strip()

            print("[Expected]", expected)

            actual = re.findall(
                r"(?<!\d)\d{6}(?!\d)",
                result.content,
            )

            assert actual == [expected], (
                f"Expected {expected}, got {actual}"
            )

            print("[PASS] Generated image understood")

            # ------------------------------------------
            # 5. Check task output
            # ------------------------------------------

            assert result.artifact is None

            print("[PASS] No unnecessary artifact")

            # ------------------------------------------
            # 6. Check actual projection execution
            # ------------------------------------------

            logs = log_buffer.getvalue()

            assert (
                "[Image Projection] Uploaded:"
                in logs
            )

            print("[PASS] Real tool image uploaded")

            assert (
                "[Image Projection] ToolMessage projected:"
                in logs
            )

            print("[PASS] Middleware projection executed")

            assert logs.count(
                "[Image Projection] Uploaded:"
            ) == 1

            print("[PASS] Only one new image upload")

            assert (
                "[Image Projection] Remote tool image deleted"
                in logs
            )

            print("[PASS] Remote tool image cleaned up")

    finally:

        projection_logger.removeHandler(
            log_handler
        )

        langfuse.flush()

    print("\n" + "=" * 60)
    print("ALL WORKSPACE IMAGE PROJECTION TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    main()