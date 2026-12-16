"""Workspace execution backend factory."""

import os

from pathlib import Path

from .function_03_docker_backend import (
    DockerSandboxBackend,
)

from .function_06_local_backend import (
    LocalRuntimeBackend,
)


def create_workspace_backend(
    *,
    execution_plan: str = "docker",
    input_files=None,
    skills_dir=None,
    runtime_python=None,
):

    if execution_plan == "docker":

        return DockerSandboxBackend(
            input_files=input_files,
            skills_dir=skills_dir,
        )

    if execution_plan == "local_runtime":

        if os.name != "nt":
            raise RuntimeError(
                "Current Local Runtime requires Windows"
            )

        runtime_python = (
            runtime_python
            or os.environ.get(
                "AILAB_RUNTIME_PYTHON"
            )
        )

        if not runtime_python:

            raise RuntimeError(
                "AILAB_RUNTIME_PYTHON is not configured"
            )

        path = Path(runtime_python).resolve()

        if not path.is_file():

            raise FileNotFoundError(path)

        return LocalRuntimeBackend(
            runtime_python=path,
            input_files=input_files,
            skills_dir=skills_dir,
        )

    raise ValueError(
        f"Unsupported execution plan: {execution_plan}"
    )