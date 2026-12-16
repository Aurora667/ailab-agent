"""AILab native Windows Runtime Backend.

Trusted local execution mode.
This is not an OS-level security sandbox.
"""
from deepagents.backends.filesystem import (
    FilesystemBackend,
)
import asyncio
from deepagents.backends.protocol import (
    ReadResult,
    WriteResult,
    EditResult,
    LsResult,
    GlobResult,
    GrepResult,
)
import os
import shlex
import shutil
import stat
import subprocess
import tempfile
import threading
import uuid

from pathlib import Path, PureWindowsPath

from deepagents.backends.sandbox import BaseSandbox

from deepagents.backends.protocol import (
    ExecuteResponse,
    FileUploadResponse,
    FileDownloadResponse,
)

from .config import (
    DEFAULT_EXECUTE_TIMEOUT,
    MAX_EXECUTE_TIMEOUT,
    MAX_FILE_BYTES,
    MAX_EXECUTE_OUTPUT_BYTES,
    READABLE_ROOTS,
    WRITABLE_ROOTS,
)


class LocalRuntimeBackend(BaseSandbox):
    execution_plan = "local_runtime"
    def __init__(
        self,
        *,
        runtime_python: str | Path,
        input_files: dict[str, bytes] | None = None,
        skills_dir: Path | None = None,
    ):

        self.runtime_python = Path(
            runtime_python
        ).resolve()

        self._input_files = dict(
            input_files or {}
        )

        self._skills_dir = (
            Path(skills_dir).resolve()
            if skills_dir is not None
            else None
        )

        self.name = (
            "ailab-local-"
            + uuid.uuid4().hex[:16]
        )

        self._temp_dir = None
        self._root = None

        self._started = False
        self._closed = False

        self._lock = threading.RLock()

    # ==============================================
    # 1. Runtime ID
    # ==============================================

    @property
    def id(self) -> str:
        return self.name

    @property
    def root(self) -> Path:

        if not self._started or self._closed:
            raise RuntimeError(
                "Local Runtime is not running."
            )

        return self._root

    # ==============================================
    # 2. Path mapping
    # ==============================================

    @staticmethod
    def _validate_component(name):

        if (
            not name
            or name in {".", ".."}
            or any(c in name for c in '\\/:*?"<>|')
            or any(ord(c) < 32 for c in name)
            or name.endswith((".", " "))
            or PureWindowsPath(name).is_reserved()
        ):
            raise ValueError("invalid_path")

    @staticmethod
    def _reject_link(path):

        try:
            info = path.lstat()
        except FileNotFoundError:
            return

        if (
            stat.S_ISLNK(info.st_mode)
            or getattr(
                info,
                "st_file_attributes",
                0,
            ) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError("invalid_path")

    def _map_path(self, path, *, writable=False):

        if (
            not isinstance(path, str)
            or not path.startswith("/")
            or "\\" in path
            or len(path) > 4096
        ):
            raise ValueError("invalid_path")

        parts = path[1:].split("/")

        for part in parts:
            self._validate_component(part)

        roots = (
            WRITABLE_ROOTS
            if writable
            else READABLE_ROOTS
        )

        if "/" + parts[0] not in roots:
            raise PermissionError(
                "permission_denied"
            )

        target = self.root

        for part in parts:
            target = target / part
            self._reject_link(target)

        if not target.resolve().is_relative_to(
            self.root
        ):
            raise ValueError("invalid_path")

        return target

    # ==============================================
    # 3. Runtime lifecycle
    # ==============================================

    def start(self):

        with self._lock:

            if self._closed:
                raise RuntimeError(
                    "Runtime has been closed."
                )

            if self._started:
                return self

            if not self.runtime_python.is_file():
                raise FileNotFoundError(
                    self.runtime_python
                )

            try:

                self._temp_dir = (
                    tempfile.TemporaryDirectory(
                        prefix=self.name + "-"
                    )
                )

                self._root = Path(
                    self._temp_dir.name
                ).resolve()

                for root in set(
                    (*READABLE_ROOTS, *WRITABLE_ROOTS)
                ):
                    (
                        self._root / root.lstrip("/")
                    ).mkdir(
                        parents=True,
                        exist_ok=True,
                    )

                # Stage original input files.
                for filename, content in (
                    self._input_files.items()
                ):

                    self._validate_component(filename)

                    if len(content) > MAX_FILE_BYTES:
                        raise ValueError(
                            "file_too_large"
                        )

                    path = (
                        self._root
                        / "input"
                        / filename
                    )

                    path.write_bytes(content)

                # Stage workspace skills.
                if self._skills_dir is not None:

                    if not self._skills_dir.is_dir():
                        raise FileNotFoundError(
                            self._skills_dir
                        )

                    for path in self._skills_dir.rglob("*"):
                        self._reject_link(path)

                    shutil.copytree(
                        self._skills_dir,
                        self._root / "skills",
                        dirs_exist_ok=True,
                    )

                self._started = True
                self._input_files.clear()

                return self

            except BaseException:

                self.close()
                raise

    def close(self):

        with self._lock:

            if self._closed:
                return

            if self._temp_dir is not None:
                self._temp_dir.cleanup()
                self._temp_dir = None

            self._started = False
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

    # ==============================================
    # 4. Local process environment
    # ==============================================

    def _build_env(self):

        # Do not inherit API keys or the Conda environment.
        allowed = {
            "SYSTEMROOT",
            "WINDIR",
            "SYSTEMDRIVE",
            "COMSPEC",
        }

        env = {
            key: value
            for key, value in os.environ.items()
            if key.upper() in allowed
        }

        system_root = Path(
            os.environ.get(
                "SystemRoot",
                r"C:\Windows",
            )
        )

        env["PATH"] = os.pathsep.join([
            str(self.runtime_python.parent),
            str(system_root / "System32"),
            str(system_root),
        ])

        temp = self.root / "tmp"

        env["TEMP"] = str(temp)
        env["TMP"] = str(temp)

        env["MPLCONFIGDIR"] = str(
            temp / "matplotlib"
        )

        env["MPLBACKEND"] = "Agg"

        env["AILAB_TASK_ROOT"] = str(self.root)

        return env

    # ==============================================
    # 5. Python execution
    # ==============================================

    def execute(
        self,
        command: str,
        *,
        timeout: int | None = None,
    ) -> ExecuteResponse:

        with self._lock:

            # Confirm lifecycle state.
            root = self.root

            timeout = (
                DEFAULT_EXECUTE_TIMEOUT
                if timeout is None
                else timeout
            )

            if timeout <= 0:
                raise ValueError(
                    "timeout must be positive"
                )

            timeout = min(
                timeout,
                MAX_EXECUTE_TIMEOUT,
            )

            try:

                args = shlex.split(
                    command,
                    posix=True,
                )

                if (
                    len(args) < 2
                    or args[0] not in {"python", "python3"}
                ):
                    raise ValueError(
                        "Only Python commands are supported "
                        "by Local Runtime V0.1."
                    )

                # Python inline code.
                if args[1] == "-c":

                    if len(args) < 3:
                        raise ValueError(
                            "Missing Python code"
                        )

                    python_args = [
                        "-c",
                        *args[2:],
                    ]

                # Python script in task workspace.
                else:

                    script = self._map_path(
                        args[1],
                        writable=True,
                    )

                    if (
                        script.suffix.lower() != ".py"
                        or not script.is_file()
                    ):
                        raise ValueError(
                            "Invalid Python script"
                        )

                    python_args = [
                        str(script),
                        *args[2:],
                    ]

                with tempfile.TemporaryFile() as output:

                    try:

                        result = subprocess.run(
                            [
                                str(self.runtime_python),
                                "-I",
                                "-B",
                                "-X",
                                "utf8",
                                *python_args,
                            ],
                            cwd=root / "workspace",
                            env=self._build_env(),
                            stdout=output,
                            stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL,
                            timeout=timeout,
                            shell=False,
                        )

                        exit_code = result.returncode

                    except subprocess.TimeoutExpired:

                        exit_code = 124

                        output.write(
                            b"\nCommand timed out.\n"
                        )

                    output.seek(0)

                    content = output.read(
                        MAX_EXECUTE_OUTPUT_BYTES + 1
                    )

                truncated = (
                    len(content)
                    > MAX_EXECUTE_OUTPUT_BYTES
                )

                return ExecuteResponse(
                    output=content[
                        :MAX_EXECUTE_OUTPUT_BYTES
                    ].decode(
                        "utf-8",
                        errors="replace",
                    ),
                    exit_code=exit_code,
                    truncated=truncated,
                )

            except (ValueError, OSError) as exc:

                return ExecuteResponse(
                    output=str(exc),
                    exit_code=1,
                    truncated=False,
                )

    # ==============================================
    # 6. Upload files
    # ==============================================

    def upload_files(
        self,
        files: list[tuple[str, bytes]],
    ) -> list[FileUploadResponse]:

        responses = []

        with self._lock:

            for virtual_path, content in files:

                try:

                    path = self._map_path(
                        virtual_path,
                        writable=True,
                    )

                    if len(content) > MAX_FILE_BYTES:
                        raise ValueError(
                            "file_too_large"
                        )

                    path.parent.mkdir(
                        parents=True,
                        exist_ok=True,
                    )

                    path.write_bytes(content)

                    error = None

                except PermissionError:
                    error = "permission_denied"

                except Exception as exc:
                    error = str(exc)

                responses.append(
                    FileUploadResponse(
                        path=virtual_path,
                        error=error,
                    )
                )

        return responses

    # ==============================================
    # 7. Download files
    # ==============================================

    def download_files(
        self,
        paths: list[str],
    ) -> list[FileDownloadResponse]:

        responses = []

        with self._lock:

            for virtual_path in paths:

                content = None

                try:

                    path = self._map_path(
                        virtual_path
                    )

                    if path.is_dir():
                        raise ValueError(
                            "is_directory"
                        )

                    if not stat.S_ISREG(
                        path.stat().st_mode
                    ):
                        raise ValueError(
                            "invalid_path"
                        )

                    with path.open("rb") as file:

                        content = file.read(
                            MAX_FILE_BYTES + 1
                        )

                    if len(content) > MAX_FILE_BYTES:
                        raise ValueError(
                            "file_too_large"
                        )

                    error = None

                except FileNotFoundError:
                    error = "file_not_found"

                except PermissionError:
                    error = "permission_denied"

                except Exception as exc:
                    error = str(exc)

                responses.append(
                    FileDownloadResponse(
                        path=virtual_path,
                        content=(
                            content
                            if error is None
                            else None
                        ),
                        error=error,
                    )
                )

        return responses
    # ==============================================
    # 8. Native filesystem adapter
    # ==============================================

    def _filesystem(self):

        return FilesystemBackend(
            root_dir=self.root,
            virtual_mode=True,
            max_file_size_mb=MAX_FILE_BYTES / (1024 * 1024),
        )

    def _check_search_path(self, path):

        path = path or "/"

        if path != "/":
            path = path.rstrip("/")
            target = self._map_path(path)
        else:
            target = self.root

        # Reject links and unexpected directories
        # before filesystem discovery.
        if target.is_dir():

            for directory, dirs, files in os.walk(
                target,
                followlinks=False,
            ):

                for name in dirs + files:

                    child = Path(directory) / name

                    self._reject_link(child)

        return path

    def ls(self, path: str) -> LsResult:

        with self._lock:

            try:

                path = self._check_search_path(path)

                result = self._filesystem().ls(path)

                if result.entries is not None:

                    result.entries = [
                        item
                        for item in result.entries
                        if "/" + item["path"].strip("/")
                        .split("/")[0] in READABLE_ROOTS
                    ]

                return result

            except (ValueError, OSError) as exc:

                return LsResult(error=str(exc))

    def read(
        self,
        file_path: str,
        offset: int = 0,
        limit: int = 2000,
    ) -> ReadResult:

        with self._lock:

            try:

                target = self._map_path(file_path)

                # Image attachment offload will be
                # connected in the next integration step.
                if target.suffix.lower() in {
                    ".png", ".jpg", ".jpeg",
                    ".webp", ".gif", ".bmp",
                    ".tif", ".tiff",
                }:

                    return ReadResult(
                        error=(
                            "Image attachment projection "
                            "is not enabled in Local Runtime yet."
                        )
                    )

                return self._filesystem().read(
                    file_path,
                    offset=offset,
                    limit=limit,
                )

            except (ValueError, OSError) as exc:

                return ReadResult(error=str(exc))

    def write(
        self,
        file_path: str,
        content: str,
    ) -> WriteResult:

        with self._lock:

            try:

                self._map_path(
                    file_path,
                    writable=True,
                )

                if len(content.encode("utf-8")) > MAX_FILE_BYTES:

                    raise ValueError("file_too_large")

                return self._filesystem().write(
                    file_path,
                    content,
                )

            except (ValueError, OSError) as exc:

                return WriteResult(error=str(exc))

    def edit(
        self,
        file_path: str,
        old_string: str,
        new_string: str,
        replace_all: bool = False,
    ) -> EditResult:

        with self._lock:

            try:

                target = self._map_path(
                    file_path,
                    writable=True,
                )

                if target.stat().st_size > MAX_FILE_BYTES:

                    raise ValueError("file_too_large")

                original = target.read_text(
                    encoding="utf-8"
                )

                count = original.count(old_string)

                if not old_string:

                    raise ValueError("Empty old_string")

                if not replace_all:

                    count = min(count, 1)

                projected_size = (
                    len(original.encode("utf-8"))
                    + count * (
                        len(new_string.encode("utf-8"))
                        - len(old_string.encode("utf-8"))
                    )
                )

                if projected_size > MAX_FILE_BYTES:

                    raise ValueError("file_too_large")

                return self._filesystem().edit(
                    file_path,
                    old_string,
                    new_string,
                    replace_all=replace_all,
                )

            except (ValueError, OSError) as exc:

                return EditResult(error=str(exc))

    def glob(
        self,
        pattern: str,
        path: str | None = None,
    ) -> GlobResult:

        with self._lock:

            try:

                path = self._check_search_path(path)

                result = self._filesystem().glob(
                    pattern,
                    path=path,
                )

                if result.matches is not None:

                    result.matches = [
                        item
                        for item in result.matches
                        if "/" + item["path"].strip("/")
                        .split("/")[0] in READABLE_ROOTS
                    ]

                return result

            except (ValueError, OSError) as exc:

                return GlobResult(error=str(exc))

    def grep(
        self,
        pattern: str,
        path: str | None = None,
        glob: str | None = None,
        *,
        max_count: int | None = None,
    ) -> GrepResult:

        with self._lock:

            try:

                # Require an explicitly permitted search root.
                # Avoid reading arbitrary task-root directories.
                if path is None or path == "/":

                    return GrepResult(
                        error=(
                            "Specify a search directory, "
                            "such as /workspace or /input."
                        )
                    )

                path = self._check_search_path(path)

                return self._filesystem().grep(
                    pattern,
                    path=path,
                    glob=glob,
                    max_count=max_count,
                )

            except (ValueError, OSError) as exc:

                return GrepResult(error=str(exc))
    # ==============================================
    # 9. Async native filesystem adapter
    # ==============================================

    async def als(
        self,
        path: str,
    ) -> LsResult:

        return await asyncio.to_thread(
            self.ls,
            path,
        )

    async def aread(
        self,
        file_path: str,
        offset: int = 0,
        limit: int = 2000,
    ) -> ReadResult:

        return await asyncio.to_thread(
            self.read,
            file_path,
            offset=offset,
            limit=limit,
        )

    async def awrite(
        self,
        file_path: str,
        content: str,
    ) -> WriteResult:

        return await asyncio.to_thread(
            self.write,
            file_path,
            content,
        )

    async def aedit(
        self,
        file_path: str,
        old_string: str,
        new_string: str,
        replace_all: bool = False,
    ) -> EditResult:

        return await asyncio.to_thread(
            self.edit,
            file_path,
            old_string,
            new_string,
            replace_all=replace_all,
        )

    async def aglob(
        self,
        pattern: str,
        path: str | None = None,
    ) -> GlobResult:

        return await asyncio.to_thread(
            self.glob,
            pattern,
            path=path,
        )

    async def agrep(
        self,
        pattern: str,
        path: str | None = None,
        glob: str | None = None,
        *,
        max_count: int | None = None,
    ) -> GrepResult:

        return await asyncio.to_thread(
            self.grep,
            pattern,
            path=path,
            glob=glob,
            max_count=max_count,
        )
    # ==============================================
    # 10. Artifact discovery
    # ==============================================

    def discover_files(self):

        from file_manager.storage import (
            EXPORT_ROOTS,
            MAX_TASK_FILES,
            MAX_TASK_BYTES,
            MAX_FILE_BYTES,
            validate_virtual_path,
        )

        with self._lock:

            inventory = []
            total_size = 0

            def on_error(exc):
                raise exc

            for virtual_root in EXPORT_ROOTS:

                root = self._map_path(
                    virtual_root.rstrip("/")
                )

                self._reject_link(root)

                if not root.is_dir():
                    raise ValueError(
                        "Invalid export root"
                    )

                for directory, dirs, names in os.walk(
                    root,
                    followlinks=False,
                    onerror=on_error,
                ):

                    dirs.sort()
                    names.sort()

                    for dirname in dirs:

                        path = Path(directory) / dirname

                        self._reject_link(path)

                        if not path.is_dir():
                            raise ValueError(
                                "Invalid export directory"
                            )

                    for filename in names:

                        path = Path(directory) / filename

                        self._reject_link(path)

                        info = path.lstat()

                        if not stat.S_ISREG(info.st_mode):
                            raise ValueError(
                                "Non-regular file rejected"
                            )

                        virtual_path = (
                            "/"
                            + path.relative_to(
                                self.root
                            ).as_posix()
                        )

                        validate_virtual_path(
                            virtual_path
                        )

                        if len(virtual_path) > 1024:
                            raise ValueError(
                                "Path exceeds limit"
                            )

                        if info.st_size > MAX_FILE_BYTES:
                            raise ValueError(
                                "File exceeds limit"
                            )

                        total_size += info.st_size

                        inventory.append({
                            "path": virtual_path,
                            "size_bytes": info.st_size,
                        })

                        if len(inventory) > MAX_TASK_FILES:
                            raise ValueError(
                                "Too many files"
                            )

                        if total_size > MAX_TASK_BYTES:
                            raise ValueError(
                                "Task size exceeds limit"
                            )

            return inventory

    # ==============================================
    # 11. Execution path resolution
    # ==============================================

    def resolve_execution_path(
        self,
        virtual_path: str,
    ) -> str:

        with self._lock:

            return str(
                self._map_path(virtual_path)
            )