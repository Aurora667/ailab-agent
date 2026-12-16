"""AILab - Local Runtime Native Filesystem Test."""

import asyncio
import time

from pathlib import Path

from sandbox_manager.function_06_local_backend import (
    LocalRuntimeBackend,
)


RUNTIME_PYTHON = Path(
    r"E:\langchainv1\ailab_runtime_builder"
    r"\build\ailab-runtime"
    r"\dependencies\python\python.exe"
)


class TestBackend(LocalRuntimeBackend):

    def execute(self, *args, **kwargs):

        raise AssertionError(
            "Native filesystem tools must not call execute()"
        )


async def test_async(backend):

    # 1. Async write
    result = await backend.awrite(
        "/workspace/async.txt",
        "async test",
    )

    assert result.error is None, result.error

    print("[PASS] Async write")

    # 2. Async read
    result = await backend.aread(
        "/workspace/async.txt"
    )

    assert result.error is None, result.error
    assert "async test" in str(result.file_data)

    print("[PASS] Async read")

    # 3. Async edit
    result = await backend.aedit(
        "/workspace/async.txt",
        "async test",
        "async updated",
    )

    assert result.error is None, result.error
    assert result.occurrences == 1

    result = await backend.aread(
        "/workspace/async.txt"
    )

    assert result.error is None, result.error
    assert "async updated" in str(result.file_data)

    print("[PASS] Async edit")

    # 4. Async ls
    result = await backend.als("/workspace")

    assert result.error is None, result.error

    assert any(
        item["path"] == "/workspace/async.txt"
        for item in result.entries
    )

    print("[PASS] Async ls")

    # 5. Async glob
    result = await backend.aglob(
        "async*.txt",
        path="/workspace",
    )

    assert result.error is None, result.error

    assert any(
        item["path"] == "/workspace/async.txt"
        for item in result.matches
    )

    print("[PASS] Async glob")

    # 6. Async grep
    result = await backend.agrep(
        "async updated",
        path="/workspace",
    )

    assert result.error is None, result.error

    assert any(
        item["path"] == "/workspace/async.txt"
        for item in result.matches
    )

    print("[PASS] Async grep")

    # 7. Async write permission
    result = await backend.awrite(
        "/input/sample.txt",
        "modified",
    )

    assert result.error is not None

    print("[PASS] Async input write rejected")

    # 8. Async path validation
    result = await backend.aread(
        "/workspace/../../outside.txt"
    )

    assert result.error is not None

    print("[PASS] Async invalid path rejected")

    print("[PASS] All async filesystem interfaces")


def main():

    print("=" * 60)
    print("AILab - Local Runtime Filesystem Test")
    print("=" * 60)

    started = time.perf_counter()

    with TestBackend(
        runtime_python=RUNTIME_PYTHON,
        input_files={
            "sample.txt": b"hello ailab\nsecond line\n",
        },
    ) as backend:

        # 1. Root listing
        result = backend.ls("/")

        assert result.error is None, result.error

        print("[Root entries]", result.entries)

        assert any(
            item["path"].rstrip("/") == "/input"
            for item in result.entries
        )

        print("[PASS] Root directory listing")

        # 2. Read original file
        result = backend.read(
            "/input/sample.txt"
        )

        assert result.error is None, result.error

        assert "hello ailab" in str(result.file_data)

        print("[PASS] Native read")

        # 3. Create file
        result = backend.write(
            "/workspace/example.txt",
            "hello runtime\nhello agent\n",
        )

        assert result.error is None, result.error

        print("[PASS] Native write")

        # 4. Edit file
        result = backend.edit(
            "/workspace/example.txt",
            "hello",
            "welcome",
            replace_all=True,
        )

        assert result.error is None, result.error

        assert result.occurrences == 2

        result = backend.read(
            "/workspace/example.txt"
        )

        assert "welcome runtime" in str(result.file_data)
        assert "welcome agent" in str(result.file_data)

        print("[PASS] Native edit")

        # 5. Glob
        result = backend.glob(
            "*.txt",
            path="/workspace",
        )

        assert result.error is None, result.error

        print("[Glob matches]", result.matches)

        assert any(
            item["path"] == "/workspace/example.txt"
            for item in result.matches
        )

        print("[PASS] Native glob")

        # 6. Grep
        result = backend.grep(
            "welcome",
            path="/workspace",
        )

        assert result.error is None, result.error

        assert len(result.matches) == 2

        print("[Grep matches]", result.matches)
        print("[PASS] Native grep")

        # 7. Read-only input
        result = backend.write(
            "/input/sample.txt",
            "modified",
        )

        assert result.error is not None

        result = backend.edit(
            "/input/sample.txt",
            "hello",
            "modified",
        )

        assert result.error is not None

        print("[PASS] Input write/edit rejected")

        # 8. Path traversal
        result = backend.read(
            "/workspace/../../outside.txt"
        )

        assert result.error is not None

        print("[PASS] Path traversal rejected")

        # 9. Skills directory
        result = backend.ls("/skills/")

        assert result.error is None, result.error

        print("[PASS] Skills directory accessible")

        # 10. Async interfaces
        asyncio.run(test_async(backend))

        # 11. Original file unchanged
        result = backend.download_files([
            "/input/sample.txt"
        ])[0]

        assert result.content == (
            b"hello ailab\nsecond line\n"
        )

        print("[PASS] Original file unchanged")

    print("[PASS] No execute() calls required")

    print(
        "[Elapsed]",
        round(time.perf_counter() - started, 3),
        "seconds",
    )

    print("=" * 60)
    print("ALL LOCAL FILESYSTEM TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    main()