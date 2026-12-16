"""AILab - Local Runtime Execution Contract Test."""

import asyncio
import csv
import io
import shlex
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


PROCESS_SCRIPT = """
import os
import sys
import csv

from pathlib import Path

root = Path(os.environ["AILAB_TASK_ROOT"])

input_dir = root / "input"
workspace_dir = root / "workspace"
output_dir = root / "output"

assert Path.cwd() == workspace_dir

assert input_dir.is_dir()
assert output_dir.is_dir()
assert workspace_dir.is_dir()

source = input_dir / "sales data.csv"

with source.open(
    encoding="utf-8",
    newline="",
) as f:

    rows = list(csv.DictReader(f))

results = []

for row in rows:

    revenue = (
        int(row["quantity"])
        * int(row["price"])
    )

    results.append({
        "product": row["product"],
        "revenue": revenue,
    })

target = output_dir / "sales summary.csv"

with target.open(
    "w",
    encoding="utf-8",
    newline="",
) as f:

    writer = csv.DictWriter(
        f,
        fieldnames=["product", "revenue"],
    )

    writer.writeheader()
    writer.writerows(results)

with target.open(
    encoding="utf-8",
    newline="",
) as f:

    restored = list(csv.DictReader(f))

assert len(restored) == 2

assert sum(
    int(row["revenue"])
    for row in restored
) == 2500

print("Executable:", sys.executable)
print("Workspace:", Path.cwd())
print("Revenue: 2500")
print("Artifact: /output/sales summary.csv")
print("PROCESSING_OK")
"""


VERIFY_SCRIPT = """
import os
import csv

from pathlib import Path

root = Path(os.environ["AILAB_TASK_ROOT"])

target = root / "output" / "sales summary.csv"

assert target.is_file()

with target.open(
    encoding="utf-8",
    newline="",
) as f:

    rows = list(csv.DictReader(f))

assert rows == [
    {"product": "A", "revenue": "1000"},
    {"product": "B", "revenue": "1500"},
]

print("VERIFICATION_OK")
"""


async def test_execution(backend):

    # 1. Native async write_file equivalent.
    result = await backend.awrite(
        "/workspace/process sales.py",
        PROCESS_SCRIPT,
    )

    assert result.error is None, result.error

    print("[PASS] Native async script write")

    # 2. Inspect script through native read.
    result = await backend.aread(
        "/workspace/process sales.py"
    )

    assert result.error is None, result.error

    assert "AILAB_TASK_ROOT" in str(
        result.file_data
    )

    print("[PASS] Script readable by native tools")

    # 3. Execute script using virtual path.
    command = (
        "python "
        + shlex.quote(
            "/workspace/process sales.py"
        )
    )

    started = time.perf_counter()

    result = await backend.aexecute(command)

    elapsed = time.perf_counter() - started

    print(result.output)

    assert result.exit_code == 0
    assert "PROCESSING_OK" in result.output

    print("[PASS] Async Python execution")

    print(
        f"[Execution time] {elapsed:.3f}s"
    )

    # 4. Discover generated file.
    result = await backend.als("/output")

    assert result.error is None, result.error

    assert any(
        item["path"]
        == "/output/sales summary.csv"
        for item in result.entries
    )

    print("[PASS] Generated file visible to ls")

    # 5. Read artifact via native read.
    result = await backend.aread(
        "/output/sales summary.csv"
    )

    assert result.error is None, result.error

    assert "1000" in str(result.file_data)
    assert "1500" in str(result.file_data)

    print("[PASS] Generated file readable")

    # 6. Run independent inline verification.
    result = await backend.aexecute(
        "python -c "
        + shlex.quote(VERIFY_SCRIPT)
    )

    assert result.exit_code == 0
    assert "VERIFICATION_OK" in result.output

    print("[PASS] Inline Python verification")

    # 7. Retrieve actual artifact bytes.
    result = backend.download_files([
        "/output/sales summary.csv"
    ])[0]

    assert result.error is None, result.error

    restored = list(
        csv.DictReader(
            io.StringIO(
                result.content.decode("utf-8")
            )
        )
    )

    assert restored == [
        {"product": "A", "revenue": "1000"},
        {"product": "B", "revenue": "1500"},
    ]

    print("[PASS] Real artifact downloaded")
    print("[PASS] Independent data validation")


def main():

    print("=" * 60)
    print("AILab - Local Runtime Execution Contract Test")
    print("=" * 60)

    original = (
        b"product,quantity,price\n"
        b"A,10,100\n"
        b"B,5,300\n"
    )

    started = time.perf_counter()

    with LocalRuntimeBackend(
        runtime_python=RUNTIME_PYTHON,
        input_files={
            "sales data.csv": original,
        },
    ) as backend:

        root = backend.root

        print("[Runtime]", backend.id)

        asyncio.run(
            test_execution(backend)
        )

        # Verify input remained unchanged.
        result = backend.download_files([
            "/input/sales data.csv"
        ])[0]

        assert result.error is None
        assert result.content == original

        print("[PASS] Original input unchanged")

        # Unsupported POSIX commands should fail.
        result = backend.execute(
            "ls -l /output"
        )

        assert result.exit_code != 0

        print("[PASS] Unsupported shell command rejected")

    assert not root.exists()

    print("[PASS] Task directory cleaned up")

    print(
        "[Total elapsed]",
        round(
            time.perf_counter() - started,
            3,
        ),
        "seconds",
    )

    print("=" * 60)
    print("ALL LOCAL EXECUTION CONTRACT TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    main()