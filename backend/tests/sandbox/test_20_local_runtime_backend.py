"""AILab Local Runtime Backend Test."""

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


SCRIPT = """
import os
import sys

from pathlib import Path

import pandas as pd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt

root = Path(os.environ["AILAB_TASK_ROOT"])

source = root / "input" / "sales.csv"
output = root / "output"

df = pd.read_csv(source)

df["revenue"] = df["quantity"] * df["price"]

df.to_excel(
    output / "sales.xlsx",
    index=False,
)

plt.bar(df["product"], df["revenue"])

plt.xlabel("Product")
plt.ylabel("Revenue")

plt.savefig(
    output / "sales.png"
)

plt.close()

restored = pd.read_excel(
    output / "sales.xlsx"
)

assert restored["revenue"].tolist() == [
    1000, 1500
]

print("Executable:", sys.executable)
print("Revenue:", df["revenue"].sum())
print("ALL PROCESSING CHECKS PASSED")
"""


def main():

    print("=" * 60)
    print("AILab - Local Runtime Backend Test")
    print("=" * 60)

    original = (
        b"product,quantity,price\\n"
        b"A,10,100\\n"
        b"B,5,300\\n"
    ).replace(b"\\n", b"\n")

    started = time.perf_counter()

    with LocalRuntimeBackend(
        runtime_python=RUNTIME_PYTHON,
        input_files={
            "sales.csv": original,
        },
    ) as backend:

        root = backend.root

        print("[PASS] Local Runtime started")
        print("[Runtime ID]", backend.id)
        print("[Task Root]", root)

        # 1. Verify original file.
        response = backend.download_files([
            "/input/sales.csv"
        ])[0]

        assert response.error is None
        assert response.content == original

        print("[PASS] Original input readable")

        # 2. Upload executable script.
        response = backend.upload_files([
            (
                "/workspace/process.py",
                SCRIPT.encode("utf-8"),
            ),
        ])[0]

        assert response.error is None, response.error

        print("[PASS] Python script uploaded")

        # 3. Execute using independent runtime.
        begin = time.perf_counter()

        result = backend.execute(
            "python /workspace/process.py"
        )

        elapsed = time.perf_counter() - begin

        print(result.output)

        assert result.exit_code == 0
        assert not result.truncated

        print("[PASS] Independent Python execution")
        print(f"[Execute time] {elapsed:.3f}s")

        # 4. Retrieve real artifacts.
        files = backend.download_files([
            "/output/sales.xlsx",
            "/output/sales.png",
        ])

        for item in files:

            assert item.error is None, item.error
            assert item.content

            print(
                "[PASS] Artifact:",
                item.path,
                len(item.content),
                "bytes",
            )

        assert files[0].content.startswith(b"PK")

        assert files[1].content.startswith(
            b"\x89PNG\r\n\x1a\n"
        )

        # 5. Original input preserved.
        response = backend.download_files([
            "/input/sales.csv",
        ])[0]

        assert response.content == original

        print("[PASS] Original input unchanged")

        # 6. File API rejects writes to input.
        response = backend.upload_files([
            ("/input/sales.csv", b"modified")
        ])[0]

        assert response.error is not None

        print("[PASS] Input write rejected by file API")

        # 7. File API rejects path traversal.
        response = backend.download_files([
            "/workspace/../../outside.txt"
        ])[0]

        assert response.error is not None

        print("[PASS] Invalid virtual path rejected")

        # 8. Execution timeout.
        command = (
            "python -c "
            + shlex.quote(
                "import time; time.sleep(10)"
            )
        )

        result = backend.execute(
            command,
            timeout=1,
        )

        assert result.exit_code == 124

        print("[PASS] Execution timeout")

    assert not root.exists()

    print("[PASS] Task directory cleaned up")

    print(
        "[Total time]",
        round(time.perf_counter() - started, 3),
        "seconds",
    )

    print("=" * 60)
    print("ALL LOCAL RUNTIME BACKEND TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    main()