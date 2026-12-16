"""AILab - Local Runtime Artifact Integration Test."""

import tempfile
import time

from pathlib import Path

from file_manager.storage import WorkspaceFileStore

from sandbox_manager.function_07_backend_factory import (
    create_workspace_backend,
)

from sandbox_manager.function_05_artifact_exporter import (
    discover_files,
    export_task,
    restore_snapshot,
)

from services.workspace_task_service import (
    validate_outputs,
)


RUNTIME_PYTHON = Path(
    r"E:\langchainv1\ailab_runtime_builder"
    r"\build\ailab-runtime"
    r"\dependencies\python\python.exe"
)


USER_ID = "local-test"
THREAD_ID = "local-artifact-test"


SCRIPT = """
import os
import csv

from pathlib import Path

root = Path(os.environ["AILAB_TASK_ROOT"])

target = root / "output" / "result.csv"

with target.open(
    "w",
    newline="",
    encoding="utf-8",
) as f:

    writer = csv.writer(f)

    writer.writerow(["product", "revenue"])
    writer.writerow(["A", 1000])
    writer.writerow(["B", 1500])

print("ARTIFACT_CREATED")
"""


def main():

    print("=" * 60)
    print("AILab - Local Runtime Artifact Test")
    print("=" * 60)

    started = time.perf_counter()

    with tempfile.TemporaryDirectory() as temp:

        store = WorkspaceFileStore(
            Path(temp) / "storage"
        )

        with create_workspace_backend(
            execution_plan="local_runtime",
            runtime_python=RUNTIME_PYTHON,
            input_files={
                "sample.txt": b"original input"
            },
        ) as backend:

            task_root = backend.root

            assert discover_files(
                backend,
                allow_empty=True,
            ) == []

            print("[PASS] Empty inventory")

            result = backend.write(
                "/workspace/process.py",
                SCRIPT,
            )

            assert result.error is None, result.error

            result = backend.execute(
                "python /workspace/process.py"
            )

            assert result.exit_code == 0, result.output

            print("[PASS] Artifact generated")

            inventory = discover_files(backend)

            paths = {
                item["path"]
                for item in inventory
            }

            assert "/output/result.csv" in paths
            assert "/workspace/process.py" in paths

            print("[PASS] Native artifact discovery")

            print("[Inventory]", inventory)

            validate_outputs(
                backend,
                require_artifact=True,
            )

            print("[PASS] Output validation")

            manifest = export_task(
                backend,
                store,
                user_id=USER_ID,
                thread_id=THREAD_ID,
                require_artifact=True,
            )

            task_id = manifest["task_id"]

            artifact = next(
                item
                for item in manifest["files"]
                if item["kind"] == "artifact"
                and item["virtual_path"]
                == "/output/result.csv"
            )

            print("[PASS] Manifest persisted")
            print("[Task ID]", task_id)
            print("[File ID]", artifact["file_id"])

        assert not task_root.exists()

        print("[PASS] Execution directory destroyed")

        # The artifact must still exist after cleanup.
        metadata, content = store.read_artifact(
            USER_ID,
            THREAD_ID,
            task_id,
            artifact["file_id"],
        )

        assert b"1000" in content
        assert b"1500" in content

        print("[PASS] Persistent artifact readable")

        # Create a completely new runtime task.
        with create_workspace_backend(
            execution_plan="local_runtime",
            runtime_python=RUNTIME_PYTHON,
            input_files={
                "previous.csv": content
            },
        ) as backend:

            restored = restore_snapshot(
                backend,
                store,
                user_id=USER_ID,
                thread_id=THREAD_ID,
                task_id=task_id,
                paths=[
                    "/workspace/process.py"
                ],
            )

            assert restored == [
                "/workspace/process.py"
            ]

            result = backend.download_files([
                "/workspace/process.py"
            ])[0]

            assert result.error is None

            assert result.content == SCRIPT.encode(
                "utf-8"
            )

            print("[PASS] Historical script restored")

            result = backend.download_files([
                "/input/previous.csv"
            ])[0]

            assert result.content == content

            print("[PASS] Historical artifact reused")

            validate_outputs(
                backend,
                require_artifact=False,
            )

            print("[PASS] Analysis mode without output")

    print(
        "[Elapsed]",
        round(time.perf_counter() - started, 3),
        "seconds",
    )

    print("=" * 60)
    print("ALL LOCAL ARTIFACT TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    main()