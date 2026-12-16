
"""Phase 09C - Multimodal Workspace integration test."""

import io
import logging
import tempfile
import uuid

from PIL import Image

from file_manager.storage import (
    WorkspaceFileStore,
)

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
# 1. Create original image
# ==================================================

def make_image():

    image = Image.new(
        "RGB",
        (4000, 2000),
        color=(255, 0, 0),
    )

    image.paste(
        (0, 0, 255),
        (2000, 0, 4000, 2000),
    )

    buffer = io.BytesIO()

    image.save(buffer, format="PNG")

    return buffer.getvalue()


# ==================================================
# 2. Agent task
# ==================================================

TASK = """
请处理用户上传的图片。

1. 分析图片中的颜色区域。
2. 找到蓝色区域，并将其完整裁剪出来。
3. 必须使用 Sandbox 中的原始图片进行处理。
4. 保留裁剪区域的原始分辨率和像素，
   不进行缩放或重新绘制。
5. 保存为 /output/blue_region.png。
6. 重新读取实际生成的图片，
   验证裁剪结果后返回文件。

请真实执行任务。
"""


# ==================================================
# 3. Independent business validation
# ==================================================

def validate_generated_image(content):

    with Image.open(io.BytesIO(content)) as image:

        image.load()

        assert image.format == "PNG"

        assert image.size == (2000, 2000), (
            f"Unexpected size: {image.size}"
        )

        rgb = image.convert("RGB")

        assert rgb.getextrema() == (
            (0, 0),
            (0, 0),
            (255, 255),
        ), "Output contains non-blue pixels"

        print("[PASS] Output format: PNG")

        print("[PASS] Output size:", image.size)

        print("[PASS] All pixels are blue")

        print("[PASS] Original resolution preserved")


# ==================================================
# 4. Run complete Workspace task
# ==================================================

def main():

    print("=" * 60)
    print("AILab - Multimodal Workspace Test")
    print("=" * 60)

    user_id = "local-demo"

    thread_id = uuid.uuid4().hex

    original = make_image()

    with tempfile.TemporaryDirectory() as temp_dir:

        store = WorkspaceFileStore(
            root=temp_dir
        )

        service = WorkspaceTaskService(
            store=store
        )

        # 1. Local upload
        metadata = store.save_upload(
            user_id,
            thread_id,
            "source.png",
            original,
        )

        print("\n[PASS] Local image uploaded")
        print("[Local File ID]", metadata["file_id"])

        # 2. Build real task
        request = WorkspaceTaskRequest(
            task=TASK,
            source=FileReference(
                kind="upload",
                file_id=metadata["file_id"],
            ),
        )

        # 3. Run actual Agent
        print("\n[Running Workspace Agent]")

        result = service.run(
            user_id=user_id,
            thread_id=thread_id,
            request=request,
        )

        print("\n[Agent Conclusion]")
        print(result.content)

        artifact = result.artifact

        print("\n[Task ID]", artifact.task_id)

        # 4. Locate actual output
        generated = next(
            (
                item
                for item in artifact.files
                if item.filename == "blue_region.png"
            ),
            None,
        )

        assert generated is not None, (
            "Expected image artifact not found"
        )

        assert generated.media_type == "image/png"

        print("[PASS] Image Artifact generated")

        # 5. Read persisted artifact
        artifact_metadata, content = (
            store.read_artifact(
                user_id,
                thread_id,
                artifact.task_id,
                generated.file_id,
            )
        )

        assert len(content) == generated.size_bytes

        print("[PASS] Persisted artifact readable")
        print("[Artifact Size]", len(content))

        # 6. Independent business validation
        validate_generated_image(content)

        # 7. Original file integrity
        _, restored_original = store.read_upload(
            user_id,
            thread_id,
            metadata["file_id"],
        )

        assert restored_original == original

        print("[PASS] Original image unchanged")

    print("\n" + "=" * 60)
    print("ALL MULTIMODAL WORKSPACE TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    main()