"""Run existing Workspace integration tests using Local Runtime."""

import os
import runpy
import sys
import time

from pathlib import Path
from unittest.mock import patch

from services import workspace_task_service


RUNTIME_PYTHON = Path(
    r"E:\langchainv1\ailab_runtime_builder"
    r"\build\ailab-runtime"
    r"\dependencies\python\python.exe"
)


original_init = (
    workspace_task_service
    .WorkspaceTaskService
    .__init__
)


def local_init(self, *args, **kwargs):

    kwargs["execution_plan"] = "local_runtime"

    kwargs["runtime_python"] = RUNTIME_PYTHON

    return original_init(
        self,
        *args,
        **kwargs,
    )


def main():

    if not RUNTIME_PYTHON.is_file():
        raise FileNotFoundError(RUNTIME_PYTHON)

    tests = {
        "analysis": (
            "tests.sandbox.test_14_workspace_analysis"
        ),
        "artifact": (
            "tests.sandbox.test_13_multimodal_workspace"
        ),
        "projection": (
            "tests.sandbox.test_18_workspace_image_projection"
        ),
    }

    selected = (
        sys.argv[1]
        if len(sys.argv) > 1
        else "analysis"
    )

    if selected not in tests:

        raise ValueError(
            f"Choose one of: {list(tests)}"
        )

    print("=" * 60)
    print("AILab - Local Runtime Workspace Agent Test")
    print("=" * 60)

    print("[Execution plan] local_runtime")
    print("[Runtime]", RUNTIME_PYTHON)
    print("[Test]", selected)

    started = time.perf_counter()

    # Avoid passing our own CLI arguments to existing tests.
    previous_argv = sys.argv[:]

    try:

        sys.argv = [tests[selected]]

        with patch.object(
            workspace_task_service.WorkspaceTaskService,
            "__init__",
            local_init,
        ):

            runpy.run_module(
                tests[selected],
                run_name="__main__",
            )

    finally:

        sys.argv = previous_argv

    print(
        "[Local Runtime total elapsed]",
        round(time.perf_counter() - started, 3),
        "seconds",
    )


if __name__ == "__main__":
    main()