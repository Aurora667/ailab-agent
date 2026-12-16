
"""Phase 09D - Workspace analysis mode test."""

import io
import re
import uuid
import secrets
import logging
import tempfile
from settings import create_observability
from PIL import Image, ImageDraw, ImageFont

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
# 1. Create image with random code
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
# 2. Run analysis task
# ==================================================

def main():

    print("=" * 60)
    print("AILab - Workspace Analysis Mode Test")
    print("=" * 60)

    user_id = "local-demo"

    thread_id = uuid.uuid4().hex

    expected = str(
        100000 + secrets.randbelow(900000)
    )

    original = make_image(expected)

    with tempfile.TemporaryDirectory() as temp_dir:

        store = WorkspaceFileStore(
            root=temp_dir
        )

        service = WorkspaceTaskService(
            store=store
        )

        metadata = store.save_upload(
            user_id,
            thread_id,
            "analysis_test.png",
            original,
        )

        print("[PASS] Image uploaded")
        print("[Expected]", expected)

        request = WorkspaceTaskRequest(
            task=(
                "识别图片中的六位数字。"
                "只返回这六位数字，不要解释。"
                "不需要修改图片或生成文件。"
                "如果可以直接识别，不需要执行代码。"
            ),
            source=FileReference(
                kind="upload",
                file_id=metadata["file_id"],
            ),
            mode="analysis",
        )

        langfuse, handler = create_observability()

        try:
            result = service.run(
                user_id=user_id,
                thread_id=thread_id,
                request=request,
                agent_config={
                    "callbacks": [handler],
                    "run_name": "workspace-analysis-agent",
                    "tags": [
                        "phase09",
                        "analysis",
                        "multimodal",
                    ],
                },
            )

            print("[Langfuse Trace ID]", handler.last_trace_id)

        finally:
            langfuse.flush()

        print("\n[Agent Answer]", result.content)

        # 1. Check model understanding
        actual = re.findall(
            r"(?<!\d)\d{6}(?!\d)",
            result.content,
        )

        assert actual == [expected], (
            f"Expected {expected}, got {actual}"
        )

        print("[PASS] Image understanding")

        # 2. No unnecessary artifact
        assert result.artifact is None

        print("[PASS] No artifact required")

        # 3. Task manifest still exists
        manifest = store.get_manifest(
            user_id,
            thread_id,
            result.task_id,
        )

        assert manifest["task_id"] == result.task_id

        assert metadata["file_id"] in (
            manifest["source_upload_ids"]
        )

        print("[PASS] Task manifest persisted")

        # 4. No deliverable files
        artifacts = [
            item
            for item in manifest["files"]
            if item["kind"] == "artifact"
        ]

        assert not artifacts

        print("[PASS] No unnecessary output files")

        print(
            "[Snapshot count]",
            len(manifest["files"]),
        )

        # 5. Original file integrity
        _, restored = store.read_upload(
            user_id,
            thread_id,
            metadata["file_id"],
        )

        assert restored == original

        print("[PASS] Original image unchanged")

    print("\n" + "=" * 60)
    print("ALL WORKSPACE ANALYSIS TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    main()