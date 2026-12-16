"""Docker-backed DeepAgents native Sandbox."""

import os
import subprocess
import tempfile
import threading
import uuid
import shutil
from pathlib import Path, PurePosixPath

from deepagents.backends.sandbox import BaseSandbox

from deepagents.backends.protocol import (
    ExecuteResponse,
    FileUploadResponse,
    FileDownloadResponse,
)

from .config import (
    SANDBOX_IMAGE,
    SANDBOX_CPU,
    SANDBOX_MEMORY,
    SANDBOX_PIDS_LIMIT,
    SANDBOX_UID,
    SANDBOX_GID,
    SANDBOX_LIFETIME_SECONDS,
    SANDBOX_TMPFS,
    DEFAULT_EXECUTE_TIMEOUT,
    MAX_EXECUTE_TIMEOUT,
    MAX_FILE_BYTES,
    MAX_EXECUTE_OUTPUT_BYTES,
    WRITABLE_ROOTS,
    READABLE_ROOTS,
)


# ==========================================================
# 1. Docker 管理命令
# ==========================================================

def docker_control(*args, timeout=60):

    result = subprocess.run(
        ["docker", *args],
        capture_output=True,
        timeout=timeout,
        shell=False,
    )

    if result.returncode != 0:

        raise RuntimeError(
            result.stderr.decode(
                "utf-8",
                errors="replace",
            ).strip()
        )

    return result.stdout.decode(
        "utf-8",
        errors="replace",
    ).strip()


# ==========================================================
# 2. 容器内部文件传输程序
# ==========================================================

# 此程序在容器内部运行，不在 Windows 宿主机运行。
# 文件内容通过 stdin/stdout 传输，不经过模型上下文。

FILE_TRANSFER_SCRIPT = r"""
import os
import stat
import sys
import tempfile

from pathlib import Path

operation = sys.argv[1]
path = Path(sys.argv[2])
max_bytes = int(sys.argv[3])


def fail(code, message):
    print(message, file=sys.stderr)
    sys.exit(code)


try:

    # 拒绝符号链接以及经过符号链接的路径
    if path.resolve() != path:
        fail(13, "invalid_path")

    if operation == "upload":

        content = sys.stdin.buffer.read(max_bytes + 1)

        if len(content) > max_bytes:
            fail(14, "file_too_large")

        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        if path.is_dir():
            fail(12, "is_directory")

        temp_path = None

        try:

            with tempfile.NamedTemporaryFile(
                dir=path.parent,
                delete=False,
            ) as temp:

                temp_path = temp.name

                temp.write(content)

            os.replace(temp_path, path)

        finally:

            if temp_path and os.path.exists(temp_path):
                os.unlink(temp_path)

    elif operation == "download":

        if path.is_dir():
            fail(12, "is_directory")

        fd = os.open(
            path,
            os.O_RDONLY
            | os.O_NOFOLLOW
            | os.O_NONBLOCK,
        )

        with os.fdopen(fd, "rb") as f:

            info = os.fstat(f.fileno())

            if not stat.S_ISREG(info.st_mode):
                fail(13, "invalid_path")

            if info.st_size > max_bytes:
                fail(14, "file_too_large")

            content = f.read(max_bytes + 1)

            if len(content) > max_bytes:
                fail(14, "file_too_large")

        sys.stdout.buffer.write(content)

    else:

        fail(13, "invalid_operation")

except FileNotFoundError:

    fail(10, "file_not_found")

except PermissionError:

    fail(11, "permission_denied")

except IsADirectoryError:

    fail(12, "is_directory")

except OSError as exc:

    fail(15, str(exc))
"""


TRANSFER_ERRORS = {

    10: "file_not_found",

    11: "permission_denied",

    12: "is_directory",

    13: "invalid_path",

    14: "file_too_large",
}


# ==========================================================
# 3. 路径校验
# ==========================================================

def normalize_path(path: str) -> str:

    if (
        not isinstance(path, str)
        or not path.startswith("/")
        or path.startswith("//")
        or "\\" in path
        or "\x00" in path
        or len(path) > 4096
    ):

        raise ValueError("invalid_path")

    if ".." in path.split("/"):

        raise ValueError("invalid_path")

    normalized = str(PurePosixPath(path))

    return normalized


def belongs_to_roots(path, roots):

    return any(
        path.startswith(root + "/")
        for root in roots
    )


# ==========================================================
# 4. Native Sandbox Backend
# ==========================================================

class DockerSandboxBackend(BaseSandbox):

    # DeepAgents 0.7.32 原生执行结果卸载能力
    enable_capture_offload = True

    def __init__(
        self,
        *,
        input_files: dict[str, bytes] | None = None,
        skills_dir: Path | None = None,
        image: str = SANDBOX_IMAGE,
    ):
        self._skills_dir = (
            Path(skills_dir).resolve()
            if skills_dir is not None
            else None
        )
        self.image = image

        self.name = (
            "ailab-sandbox-"
            + uuid.uuid4().hex[:16]
        )

        self._container_id = None

        self._started = False

        self._closed = False

        self._lock = threading.RLock()

        self._input_files = dict(
            input_files or {}
        )

        self._temp_dir = None

    # ------------------------------------------------------
    # 5. Sandbox ID
    # ------------------------------------------------------

    @property
    def id(self) -> str:

        return self._container_id or self.name

    # ------------------------------------------------------
    # 6. 生命周期管理
    # ------------------------------------------------------

    def start(self):

        with self._lock:

            if self._closed:
                raise RuntimeError(
                    "Sandbox has been closed."
                )

            if self._started:
                return self

            try:

                # 创建独立的宿主机输入目录
                self._temp_dir = (
                    tempfile.TemporaryDirectory(
                        prefix="ailab-sandbox-"
                    )
                )

                task_dir = Path(
                    self._temp_dir.name
                ).resolve()

                input_dir = task_dir / "input"

                input_dir.mkdir()

                staged_skills_dir = None

                if self._skills_dir is not None:

                    if not self._skills_dir.is_dir():

                        raise FileNotFoundError(
                            f"Skills directory not found: "
                            f"{self._skills_dir}"
                        )

                    # 第一版仅复制平台审核过的内置 Skills
                    if any(
                        path.is_symlink()
                        for path in self._skills_dir.rglob("*")
                    ):

                        raise ValueError(
                            "Symlinks are not allowed in workspace skills."
                        )

                    staged_skills_dir = task_dir / "skills"

                    shutil.copytree(
                        self._skills_dir,
                        staged_skills_dir,
                        symlinks=True,
                    )

                for filename, content in (
                    self._input_files.items()
                ):

                    # 第一版只允许直接文件名
                    if (
                        not filename
                        or filename in {".", ".."}
                        or "/" in filename
                        or "\\" in filename
                        or ":" in filename
                        or "\x00" in filename
                    ):

                        raise ValueError(
                            f"Invalid filename: {filename}"
                        )

                    if len(content) > MAX_FILE_BYTES:

                        raise ValueError(
                            f"Input file too large: {filename}"
                        )

                    (input_dir / filename).write_bytes(
                        content
                    )

                args = [

                    "run",

                    "--detach",

                    "--rm",

                    "--init",

                    "--name", self.name,

                    "--label",
                    "ailab.sandbox=native-backend",

                    "--network", "none",

                    "--read-only",

                    "--cap-drop", "ALL",

                    "--security-opt",
                    "no-new-privileges=true",

                    "--cpus", SANDBOX_CPU,

                    "--memory", SANDBOX_MEMORY,

                    "--pids-limit",
                    str(SANDBOX_PIDS_LIMIT),

                    "--user",
                    f"{SANDBOX_UID}:{SANDBOX_GID}",

                    "--workdir", "/workspace",

                    "--mount",
                    (
                        "type=bind,"
                        f"source={input_dir},"
                        "target=/input,"
                        "readonly"
                    ),
                ]
                # 将当前任务的 Skill 快照以只读方式挂载
                if staged_skills_dir is not None:

                    args.extend([

                        "--mount",

                        (
                            "type=bind,"
                            f"source={staged_skills_dir},"
                            "target=/skills,"
                            "readonly"
                        ),
                    ])
                # 为工作目录创建 tmpfs
                for path, size in SANDBOX_TMPFS.items():

                    args.extend([

                        "--tmpfs",

                        (
                            f"{path}:rw,nosuid,nodev,"
                            f"size={size},"
                            f"uid={SANDBOX_UID},"
                            f"gid={SANDBOX_GID},"
                            "mode=0700"
                        ),
                    ])

                args.extend([

                    self.image,

                    "sleep",

                    str(SANDBOX_LIFETIME_SECONDS),
                ])

                # 即使启动命令超时，也尝试清理对应名称
                self._started = True

                self._container_id = docker_control(
                    *args
                )

                self._input_files.clear()

                return self

            except BaseException:

                self.close()

                raise

    def close(self):

        with self._lock:

            if self._closed:
                return

            if self._started:

                result = subprocess.run(

                    [
                        "docker",
                        "rm",
                        "-f",
                        self.name,
                    ],

                    capture_output=True,

                    timeout=30,

                    shell=False,
                )

                if result.returncode != 0:

                    error = result.stderr.decode(
                        "utf-8",
                        errors="replace",
                    )

                    if "No such container" not in error:

                        raise RuntimeError(error)

                self._started = False

            if self._temp_dir is not None:

                self._temp_dir.cleanup()

                self._temp_dir = None

            self._closed = True

    def __enter__(self):

        return self.start()

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ):

        self.close()

        return False

    # ------------------------------------------------------
    # 7. 底层容器执行
    # ------------------------------------------------------

    def _exec(
        self,
        args,
        *,
        data=b"",
        timeout=DEFAULT_EXECUTE_TIMEOUT,
        output_limit=MAX_EXECUTE_OUTPUT_BYTES,
        merge_stderr=False,
    ):

        with self._lock:

            if self._closed or not self._started:

                raise RuntimeError(
                    "Sandbox is not running."
                )

            stdout_data = bytearray()

            stderr_data = bytearray()

            truncated = [False]

            def drain(pipe, buffer, limit):

                try:

                    while True:

                        chunk = pipe.read(65536)

                        if not chunk:
                            break

                        remaining = max(
                            limit - len(buffer),
                            0,
                        )

                        buffer.extend(
                            chunk[:remaining]
                        )

                        if len(chunk) > remaining:

                            truncated[0] = True

                finally:

                    pipe.close()

            # 使用临时 stdin 文件，避免 Windows 命令长度限制
            # 同时避免文件二进制内容作为命令行参数。
            with tempfile.TemporaryFile() as input_stream:

                input_stream.write(data)

                input_stream.seek(0)

                process = subprocess.Popen(

                    [
                        "docker",
                        "exec",
                        "-i",
                        self.name,
                        *args,
                    ],

                    stdin=input_stream,

                    stdout=subprocess.PIPE,

                    stderr=(
                        subprocess.STDOUT
                        if merge_stderr
                        else subprocess.PIPE
                    ),

                    shell=False,
                )

                readers = [

                    threading.Thread(

                        target=drain,

                        args=(
                            process.stdout,
                            stdout_data,
                            output_limit,
                        ),

                        daemon=True,
                    ),
                ]

                if not merge_stderr:

                    readers.append(

                        threading.Thread(

                            target=drain,

                            args=(
                                process.stderr,
                                stderr_data,
                                65536,
                            ),

                            daemon=True,
                        )
                    )

                for reader in readers:

                    reader.start()

                try:

                    exit_code = process.wait(
                        timeout=timeout
                    )

                except subprocess.TimeoutExpired:

                    process.kill()

                    process.wait()

                    # 只终止 Docker CLI 不够。
                    # 销毁容器，确保内部任务一起终止。
                    self.close()

                    raise

                finally:

                    for reader in readers:

                        reader.join(timeout=5)

            return (

                bytes(stdout_data),

                bytes(stderr_data),

                exit_code,

                truncated[0],
            )

    # ------------------------------------------------------
    # 8. 原生 Execute 接口
    # ------------------------------------------------------

    def execute(
        self,
        command: str,
        *,
        timeout: int | None = None,
    ) -> ExecuteResponse:

        if timeout is None:

            timeout = DEFAULT_EXECUTE_TIMEOUT

        if timeout <= 0:

            raise ValueError(
                "timeout must be positive."
            )

        timeout = min(
            timeout,
            MAX_EXECUTE_TIMEOUT,
        )

        # 命令通过 stdin 进入容器，
        # 然后由容器内部的 Linux shell 执行。
        launcher = (
            "import os, sys; "
            "command = sys.stdin.read(); "
            "os.execv('/bin/sh', "
            "['sh', '-c', command])"
        )

        try:

            output, _, exit_code, truncated = (
                self._exec(

                    ["python", "-c", launcher],

                    data=command.encode("utf-8"),

                    timeout=timeout,

                    merge_stderr=True,
                )
            )

            return ExecuteResponse(

                output=output.decode(
                    "utf-8",
                    errors="replace",
                ),

                exit_code=exit_code,

                truncated=truncated,
            )

        except subprocess.TimeoutExpired:

            return ExecuteResponse(

                output=(
                    "Command timed out. "
                    "Sandbox was destroyed."
                ),

                exit_code=124,

                truncated=False,
            )

    # ------------------------------------------------------
    # 9. 原生 Upload Files 接口
    # ------------------------------------------------------

    def upload_files(
        self,
        files: list[tuple[str, bytes]],
    ) -> list[FileUploadResponse]:

        responses = []

        for original_path, content in files:

            try:

                path = normalize_path(
                    original_path
                )

                if not belongs_to_roots(
                    path,
                    WRITABLE_ROOTS,
                ):

                    responses.append(

                        FileUploadResponse(

                            path=original_path,

                            error="permission_denied",
                        )
                    )

                    continue

                if len(content) > MAX_FILE_BYTES:

                    raise ValueError(
                        "file_too_large"
                    )

                _, stderr, exit_code, truncated = (
                    self._exec(

                        [
                            "python",
                            "-c",
                            FILE_TRANSFER_SCRIPT,
                            "upload",
                            path,
                            str(MAX_FILE_BYTES),
                        ],

                        data=content,
                    )
                )

                error = None

                if exit_code != 0:

                    error = TRANSFER_ERRORS.get(

                        exit_code,

                        stderr.decode(
                            "utf-8",
                            errors="replace",
                        ).strip()
                        or "upload_failed",
                    )

                elif truncated:

                    error = "transfer_output_truncated"

                responses.append(

                    FileUploadResponse(

                        path=original_path,

                        error=error,
                    )
                )

            except Exception as exc:

                responses.append(

                    FileUploadResponse(

                        path=original_path,

                        error=str(exc),
                    )
                )

        return responses

    # ------------------------------------------------------
    # 10. 原生 Download Files 接口
    # ------------------------------------------------------

    def download_files(
        self,
        paths: list[str],
    ) -> list[FileDownloadResponse]:

        responses = []

        for original_path in paths:

            try:

                path = normalize_path(
                    original_path
                )

                if not belongs_to_roots(
                    path,
                    READABLE_ROOTS,
                ):

                    responses.append(

                        FileDownloadResponse(

                            path=original_path,

                            error="permission_denied",
                        )
                    )

                    continue

                content, stderr, exit_code, truncated = (
                    self._exec(

                        [

                            "python",

                            "-c",

                            FILE_TRANSFER_SCRIPT,

                            "download",

                            path,

                            str(MAX_FILE_BYTES),
                        ],

                        output_limit=MAX_FILE_BYTES,
                    )
                )

                if exit_code == 0 and not truncated:

                    responses.append(

                        FileDownloadResponse(

                            path=original_path,

                            content=content,

                            error=None,
                        )
                    )

                else:

                    error = (

                        "transfer_output_truncated"

                        if truncated

                        else TRANSFER_ERRORS.get(

                            exit_code,

                            stderr.decode(
                                "utf-8",
                                errors="replace",
                            ).strip()
                            or "download_failed",
                        )
                    )

                    responses.append(

                        FileDownloadResponse(

                            path=original_path,

                            content=None,

                            error=error,
                        )
                    )

            except Exception as exc:

                responses.append(

                    FileDownloadResponse(

                        path=original_path,

                        content=None,

                        error=str(exc),
                    )
                )

        return responses