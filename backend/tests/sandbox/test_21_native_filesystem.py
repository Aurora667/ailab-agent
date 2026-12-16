"""AILab - Native Filesystem Interface Probe."""

import inspect

from pathlib import Path
from importlib.metadata import version

from deepagents.backends.sandbox import BaseSandbox

from deepagents.backends.protocol import ExecuteResponse

from sandbox_manager.function_06_local_backend import (
    LocalRuntimeBackend,
)


RUNTIME_PYTHON = Path(
    r"E:\langchainv1\ailab_runtime_builder"
    r"\build\ailab-runtime"
    r"\dependencies\python\python.exe"
)

REPORT = []


class ProbeBackend(LocalRuntimeBackend):

    def execute(self, command, *args, **kwargs):

        # Inspect native commands without executing them.
        REPORT.append(
            f"\n[NATIVE EXECUTE COMMAND]\n{command}\n"
        )

        print(
            "[Intercepted command]",
            repr(command)[:300],
        )

        return ExecuteResponse(
            output="Command intercepted by interface probe",
            exit_code=97,
            truncated=False,
        )


def probe(backend, name, *args, **kwargs):

    print(f"\n--- {name} ---")

    method = getattr(backend, name, None)

    if method is None:
        print("[UNAVAILABLE]")
        return

    print("[Signature]", inspect.signature(method))

    try:

        result = method(*args, **kwargs)

        print("[Result]", repr(result)[:500])

        REPORT.append(
            f"\n[{name} RESULT]\n{result!r}\n"
        )

    except Exception as exc:

        print(
            "[Exception]",
            type(exc).__name__,
            str(exc),
        )

        REPORT.append(
            f"\n[{name} ERROR]\n{exc!r}\n"
        )


def main():

    print("=" * 60)
    print("AILab - Native Filesystem Interface Probe")
    print("=" * 60)

    print("[DeepAgents]", version("deepagents"))
    print("[Source]", inspect.getfile(BaseSandbox))

    methods = [
        "ls_info",
        "read",
        "write",
        "edit",
        "glob_info",
        "grep_raw",
        "als_info",
        "aread",
        "awrite",
        "aedit",
        "aglob_info",
        "agrep_raw",
    ]

    print("\n[BaseSandbox interfaces]")

    for name in methods:

        method = getattr(BaseSandbox, name, None)

        if method is None:
            continue

        print(name, inspect.signature(method))

        try:
            REPORT.append(
                f"\n===== {name} =====\n"
                + inspect.getsource(method)
            )
        except (OSError, TypeError):
            pass

    # Check whether FilesystemBackend can be reused.
    try:

        from deepagents.backends.filesystem import (
            FilesystemBackend,
        )

        print(
            "\n[FilesystemBackend]",
            inspect.signature(FilesystemBackend),
        )

        REPORT.append(
            "\n[FilesystemBackend constructor]\n"
            + inspect.getsource(FilesystemBackend.__init__)
        )

    except Exception as exc:

        print("[FilesystemBackend]", repr(exc))

    print("\n[Native filesystem probes]")

    with ProbeBackend(
        runtime_python=RUNTIME_PYTHON,
        input_files={
            "sample.txt": b"hello ailab\n",
        },
    ) as backend:

        backend.upload_files([
            (
                "/workspace/sample.txt",
                b"hello ailab\n",
            )
        ])

        probe(backend, "ls_info", "/")

        probe(backend, "ls_info", "/workspace")

        probe(
            backend,
            "read",
            "/input/sample.txt",
        )

        probe(
            backend,
            "write",
            "/workspace/created.txt",
            "Hello Runtime",
        )

        probe(
            backend,
            "edit",
            "/workspace/sample.txt",
            "hello",
            "welcome",
        )

        probe(
            backend,
            "glob_info",
            "*.txt",
            path="/workspace",
        )

        probe(
            backend,
            "grep_raw",
            "hello",
            path="/workspace",
        )

    output = (
        Path(__file__).parent
        / "_test_output"
        / "native_filesystem_probe.txt"
    )

    output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    output.write_text(
        "\n".join(REPORT),
        encoding="utf-8",
    )

    print("\n[Report]", output)

    print("=" * 60)
    print("NATIVE FILESYSTEM PROBE COMPLETED")
    print("=" * 60)


if __name__ == "__main__":
    main()