
"""Task-scoped attachment offload test."""

import asyncio
import base64
import io

from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from services.multimodal_projection import (
    ATTACHMENT_KEY,
    TaskImageRegistry,
    MultimodalProjectionMiddleware,
)

from tests.sandbox.test_17_image_projection import (
    MockFilesClient,
    passthrough,
)


def make_image(color):

    buffer = io.BytesIO()

    Image.new(
        "RGB",
        (200, 100),
        color,
    ).save(buffer, format="PNG")

    return buffer.getvalue()


class MockBackend:

    def __init__(self, content):

        self.content = content

    def download_files(self, paths):

        return [
            SimpleNamespace(
                path=paths[0],
                content=self.content,
                error=None,
            )
        ]


def make_request(path, call_id):

    return SimpleNamespace(
        tool=object(),
        tool_call={
            "name": "read_file",
            "args": {"file_path": path},
            "id": call_id,
        },
    )


async def main():

    print("=" * 60)
    print("AILab - Attachment Offload Test")
    print("=" * 60)

    original = make_image("blue")

    client = MockFilesClient()

    backend = MockBackend(original)

    registry = TaskImageRegistry(
        files_client=client,
        prepare_file=passthrough,
    )

    middleware = MultimodalProjectionMiddleware(
        registry=registry,
        backend=backend,
    )

    def native_handler(request):

        raise AssertionError(
            "Native image read should not execute"
        )

    async def native_async_handler(request):

        raise AssertionError(
            "Native image read should not execute"
        )

    try:

        request = make_request(
            "/output/chart.png",
            "call_001",
        )

        message = middleware.wrap_tool_call(
            request,
            native_handler,
        )

        assert message.status == "success"

        print("[PASS] Native image read intercepted")

        ref = message.artifact[ATTACHMENT_KEY]

        attachment_id = ref["attachment_id"]

        assert attachment_id.startswith("sha256:")

        encoded = base64.b64encode(
            original
        ).decode("ascii")

        assert encoded not in (
            message.model_dump_json()
        )

        print("[PASS] No Base64 in ToolMessage")

        # Verify that the actual image bytes exist.
        path, _ = registry._attachments[
            attachment_id
        ]

        assert path.read_bytes() == original

        print("[PASS] Local image bytes preserved")

        # No upload until model projection.
        assert len(client.uploaded) == 0

        projected = registry.project_messages(
            [message]
        )[0]

        assert projected.content[1]["type"] == "file"

        assert len(client.uploaded) == 1

        assert message.tool_call_id == (
            projected.tool_call_id
        )

        print("[PASS] Attachment projected to File ID")

        # Repeat reading the same image.
        same = await middleware.awrap_tool_call(
            make_request(
                "/output/chart.png",
                "call_002",
            ),
            native_async_handler,
        )

        assert same.artifact[ATTACHMENT_KEY][
            "attachment_id"
        ] == attachment_id

        registry.project_messages([same])

        assert len(client.uploaded) == 1

        print("[PASS] Local and remote cache reused")

        # Overwrite the same Sandbox path.
        backend.content = make_image("red")

        updated = middleware.wrap_tool_call(
            make_request(
                "/output/chart.png",
                "call_003",
            ),
            native_handler,
        )

        new_id = updated.artifact[ATTACHMENT_KEY][
            "attachment_id"
        ]

        assert new_id != attachment_id

        assert path.read_bytes() == original

        registry.project_messages([updated])

        assert len(client.uploaded) == 2

        print("[PASS] Image versions preserved")

        # Text file must use the native tool.
        sentinel = object()

        text_result = middleware.wrap_tool_call(
            make_request(
                "/skills/image/SKILL.md",
                "call_004",
            ),
            lambda request: sentinel,
        )

        assert text_result is sentinel

        print("[PASS] Native text read preserved")

        local_dir = Path(
            registry._attachment_dir.name
        )

    finally:

        registry.close()

    assert not local_dir.exists()

    assert len(client.deleted) == 2

    print("[PASS] Local attachments cleaned up")
    print("[PASS] Remote images cleaned up")

    print("=" * 60)
    print("ALL ATTACHMENT OFFLOAD TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())