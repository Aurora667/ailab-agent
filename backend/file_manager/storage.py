"""AILab Workspace persistent file storage."""

import hashlib
import io
import json
import re
import shutil
import tempfile
import uuid
import zipfile
from PIL import Image
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath


# ==================================================
# 1. 基础配置
# ==================================================

DEFAULT_STORAGE_ROOT = (
    Path(__file__).resolve().parents[2]
    / "workspace_storage"
)

MAX_UPLOAD_BYTES = 20 * 1024 * 1024

MAX_FILE_BYTES = 50 * 1024 * 1024

MAX_TASK_BYTES = 100 * 1024 * 1024

MAX_TASK_FILES = 128

MAX_XLSX_EXPANDED_BYTES = 200 * 1024 * 1024

MAX_XLSX_ENTRIES = 10000

XLSX_MIME_TYPE = (
    "application/vnd.openxmlformats-"
    "officedocument.spreadsheetml.sheet"
)
# 通用文件类型配置
SUPPORTED_FILE_TYPES = {
    ".xlsx": XLSX_MIME_TYPE,
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".json": "application/json",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

IMAGE_FORMATS = {
    ".png": "PNG",
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".webp": "WEBP",
}

# 防止异常图片解压后占用过多内存
MAX_IMAGE_PIXELS = 25_000_000
SNAPSHOT_ROOTS = (
    "/workspace",
    "/large_tool_results",
    "/context",
)

EXPORT_ROOTS = (
    *SNAPSHOT_ROOTS,
    "/output",
)


# ==================================================
# 2. 通用辅助函数
# ==================================================

def new_id():

    return uuid.uuid4().hex


def utc_now():

    return datetime.now(
        timezone.utc
    ).isoformat()


def sha256_bytes(data):

    return hashlib.sha256(data).hexdigest()


def validate_scope_id(value):

    if not isinstance(value, str):

        raise ValueError("Invalid scope ID")

    if not re.fullmatch(
        r"[a-z0-9][a-z0-9_-]{0,63}",
        value,
    ):

        raise ValueError("Invalid scope ID")

    return value


def validate_file_id(value):

    if not isinstance(value, str):

        raise ValueError("Invalid file ID")

    if not re.fullmatch(
        r"[0-9a-f]{32}",
        value,
    ):

        raise ValueError("Invalid file ID")

    return value


# ==================================================
# 3. 文件名及虚拟路径验证
# ==================================================

def validate_filename(filename):

    if (
        not isinstance(filename, str)
        or not filename
        or len(filename) > 120
        or filename in {".", ".."}
        or filename.endswith((" ", "."))
        or any(
            char in '<>:"/\\|?*'
            or ord(char) < 32
            or ord(char) == 127
            for char in filename
        )
    ):

        raise ValueError("Unsafe filename")

    stem = filename.split(".")[0].rstrip(" ")

    # Windows 保留设备名称
    if re.fullmatch(
        r"CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]",
        stem,
        flags=re.IGNORECASE,
    ):

        raise ValueError("Reserved filename")

    return filename


def validate_virtual_path(path):

    if (
        not isinstance(path, str)
        or len(path) > 1024
        or not path.startswith("/")
        or "\\" in path
        or any(
            ord(char) < 32 or ord(char) == 127
            for char in path
        )
        or any(
            part in {"", ".", ".."}
            for part in path.split("/")[1:]
        )
        or str(PurePosixPath(path)) != path
    ):

        raise ValueError("Invalid sandbox path")

    if not any(
        path.startswith(root + "/")
        for root in EXPORT_ROOTS
    ):

        raise ValueError(
            "Path is outside export directories"
        )

    return path


# ==================================================
# 4. XLSX 基础格式检查
# ==================================================

def validate_xlsx(data):

    if (
        not data
        or len(data) > MAX_FILE_BYTES
        or not data.startswith(b"PK\x03\x04")
    ):

        raise ValueError("Invalid XLSX file")

    try:

        with zipfile.ZipFile(
            io.BytesIO(data)
        ) as archive:

            entries = archive.infolist()

            if len(entries) > MAX_XLSX_ENTRIES:

                raise ValueError(
                    "Too many XLSX ZIP entries"
                )

            expanded_size = sum(
                item.file_size
                for item in entries
            )

            if expanded_size > MAX_XLSX_EXPANDED_BYTES:

                raise ValueError(
                    "XLSX expanded size exceeds limit"
                )

            names = set()

            for item in entries:

                name = item.filename

                if (
                    not name
                    or name.startswith("/")
                    or "\\" in name
                    or ":" in name
                    or "\x00" in name
                    or ".." in name.split("/")
                    or item.flag_bits & 1
                ):

                    raise ValueError(
                        "Unsafe XLSX archive member"
                    )

                key = name.casefold()

                if key in names:

                    raise ValueError(
                        "Duplicate ZIP member"
                    )

                names.add(key)

                if key.endswith("/vbaproject.bin"):

                    raise ValueError(
                        "Macro content is not supported"
                    )

            required = {
                "[content_types].xml",
                "_rels/.rels",
                "xl/workbook.xml",
            }

            if not required.issubset(names):

                raise ValueError(
                    "Missing XLSX package members"
                )

    except zipfile.BadZipFile as exc:

        raise ValueError(
            "Invalid XLSX ZIP package"
        ) from exc

def get_file_media_type(filename):
    suffix = Path(filename).suffix.lower()

    return SUPPORTED_FILE_TYPES.get(
        suffix,
        "application/octet-stream",
    )


def validate_image(filename, data):
    suffix = Path(filename).suffix.lower()
    expected_format = IMAGE_FORMATS[suffix]

    try:
        with Image.open(
            io.BytesIO(data),
            formats=[expected_format],
        ) as image:

            width, height = image.size

            if width * height > MAX_IMAGE_PIXELS:
                raise ValueError(
                    "Image pixel count exceeds limit"
                )

            if getattr(image, "n_frames", 1) > 1:
                raise ValueError(
                    "Animated images are not supported yet"
                )

            image.verify()

        # 重新打开并解码，检查实际像素数据
        with Image.open(
            io.BytesIO(data),
            formats=[expected_format],
        ) as image:
            image.load()

    except (
        OSError,
        SyntaxError,
        Image.DecompressionBombError,
    ) as exc:
        raise ValueError("Invalid image file") from exc


def validate_supported_file(filename, data):
    suffix = Path(filename).suffix.lower()

    if suffix not in SUPPORTED_FILE_TYPES:
        raise ValueError(
            f"Unsupported file type: {suffix}"
        )

    if not data or len(data) > MAX_FILE_BYTES:
        raise ValueError("Invalid file size")

    # Excel
    if suffix == ".xlsx":
        validate_xlsx(data)

    # Image
    elif suffix in IMAGE_FORMATS:
        validate_image(filename, data)

    # Text-based files
    elif suffix in {".csv", ".txt", ".md", ".json"}:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError(
                "File must use UTF-8 encoding"
            ) from exc

        if "\x00" in text:
            raise ValueError("Invalid text file")

        if suffix == ".json":
            json.loads(text)
# ==================================================
# 5. JSON 及原子发布
# ==================================================

def write_json(path, data):

    path.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def read_json(path):

    if not path.is_file():

        raise FileNotFoundError(
            "File or task not found"
        )

    return json.loads(
        path.read_text(encoding="utf-8")
    )


@contextmanager
def atomic_directory(parent, target_id):

    parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    staging = Path(
        tempfile.mkdtemp(
            prefix=".staging-",
            dir=parent,
        )
    )

    try:

        yield staging

        # 全部文件写入成功后才正式发布
        staging.rename(
            parent / target_id
        )

    finally:

        if staging.exists():

            shutil.rmtree(staging)


# ==================================================
# 6. 文件 Metadata
# ==================================================

def build_file_metadata(
    data,
    *,
    filename,
    kind,
    virtual_path=None,
):

    return {
        "file_id": new_id(),

        "filename": filename,

        "kind": kind,

        "virtual_path": virtual_path,

        "size_bytes": len(data),

        "sha256": sha256_bytes(data),

        "media_type": (
            get_file_media_type(filename)
            if kind in {"upload", "artifact"}
            else "application/octet-stream"
        ),

        "created_at": utc_now(),
    }


def read_verified_file(path, metadata):

    size = metadata["size_bytes"]

    if (
        type(size) is not int
        or not 0 <= size <= MAX_FILE_BYTES
    ):

        raise ValueError("Invalid stored file size")

    with path.open("rb") as f:

        data = f.read(size + 1)

    if len(data) != size:

        raise ValueError("File size mismatch")

    if sha256_bytes(data) != metadata["sha256"]:

        raise ValueError("File SHA256 mismatch")

    return data


# ==================================================
# 7. Workspace File Store
# ==================================================

class WorkspaceFileStore:

    def __init__(
        self,
        root=DEFAULT_STORAGE_ROOT,
    ):

        self.root = Path(root).resolve()

    def _thread_dir(
        self,
        user_id,
        thread_id,
    ):

        user_id = validate_scope_id(user_id)

        thread_id = validate_scope_id(thread_id)

        return (
            self.root
            / "users"
            / f"u_{user_id}"
            / "threads"
            / f"t_{thread_id}"
        )

    # --------------------------------------------------
    # 保存用户上传文件
    # --------------------------------------------------

    def save_upload(
        self,
        user_id,
        thread_id,
        filename,
        data,
    ):

        validate_filename(filename)

        if not data or len(data) > MAX_UPLOAD_BYTES:

            raise ValueError(
                "Invalid upload file size"
            )

        validate_supported_file(filename, data)

        metadata = build_file_metadata(

            data,

            filename=filename,

            kind="upload",
        )

        metadata.update({

            "user_id": user_id,

            "thread_id": thread_id,
        })

        parent = (
            self._thread_dir(
                user_id,
                thread_id,
            )
            / "uploads"
        )

        with atomic_directory(
            parent,
            metadata["file_id"],
        ) as staging:

            (staging / "data.bin").write_bytes(
                data
            )

            write_json(
                staging / "metadata.json",
                metadata,
            )

        return metadata

    # --------------------------------------------------
    # 获取用户上传文件
    # --------------------------------------------------

    def read_upload(
        self,
        user_id,
        thread_id,
        file_id,
    ):

        validate_file_id(file_id)

        folder = (
            self._thread_dir(
                user_id,
                thread_id,
            )
            / "uploads"
            / file_id
        )

        metadata = read_json(
            folder / "metadata.json"
        )

        if (
            metadata["user_id"] != user_id
            or metadata["thread_id"] != thread_id
            or metadata["file_id"] != file_id
            or metadata["kind"] != "upload"
        ):

            raise ValueError("Upload scope mismatch")

        data = read_verified_file(
            folder / "data.bin",
            metadata,
        )

        return metadata, data

    # --------------------------------------------------
    # 保存完整任务快照
    # --------------------------------------------------

    def save_task(
        self,
        user_id,
        thread_id,
        files,
        *,
        source_upload_ids=None,
        source_artifact=None,
        restored_from=None,
        require_artifact=True,
        task_id=None,
        conclusion=None,
    ):

        source_upload_ids = list(
            source_upload_ids or []
        )

        # 验证原始输入属于当前用户及会话
        for file_id in source_upload_ids:

            self.read_upload(
                user_id,
                thread_id,
                file_id,
            )
        # 验证历史产物来自当前用户及会话
        if source_artifact is not None:

            self.read_artifact(
                user_id,
                thread_id,
                source_artifact["task_id"],
                source_artifact["file_id"],
            )

        # 验证恢复来源及内部文件路径
        if restored_from is not None:

            previous = self.get_manifest(
                user_id,
                thread_id,
                restored_from["task_id"],
            )

            available_paths = {
                item["virtual_path"]
                for item in previous["files"]
                if item["kind"] == "snapshot"
            }

            if not set(
                restored_from["paths"]
            ).issubset(available_paths):

                raise ValueError(
                    "Invalid historical snapshot reference"
                )
        min_files = 1 if require_artifact else 0

        if not min_files <= len(files) <= MAX_TASK_FILES:

            raise ValueError(
                "Invalid task file count"
            )

        total_size = sum(
            len(data)
            for _, data in files
        )

        if total_size > MAX_TASK_BYTES:

            raise ValueError(
                "Task storage quota exceeded"
            )

        task_id = validate_file_id(task_id) if task_id is not None else new_id()

        parent = (
            self._thread_dir(
                user_id,
                thread_id,
            )
            / "tasks"
        )

        manifest = {

            "schema_version": 1,

            "task_id": task_id,

            "user_id": user_id,

            "thread_id": thread_id,

            "created_at": utc_now(),

            "source_upload_ids": source_upload_ids,

            "source_artifact": source_artifact,

            "restored_from": restored_from,

            "files": [],
        }
        if conclusion is not None:
            manifest["conclusion"] = conclusion

        seen = set()

        with atomic_directory(
            parent,
            task_id,
        ) as staging:

            blobs = staging / "blobs"

            blobs.mkdir()

            for virtual_path, data in files:

                validate_virtual_path(
                    virtual_path
                )

                if virtual_path in seen:

                    raise ValueError(
                        "Duplicate virtual path"
                    )

                seen.add(virtual_path)

                if len(data) > MAX_FILE_BYTES:

                    raise ValueError(
                        "File size exceeds limit"
                    )

                filename = PurePosixPath(
                    virtual_path
                ).name

                kind = (

                    "artifact"

                    if virtual_path.startswith(
                        "/output/"
                    )

                    else "snapshot"
                )

                if kind == "artifact":

                    validate_filename(filename)

                    validate_supported_file(
                        filename,
                        data,
                    )

                metadata = build_file_metadata(

                    data,

                    filename=filename,

                    kind=kind,

                    virtual_path=virtual_path,
                )

                blob_path = (
                    blobs
                    / f"{metadata['file_id']}.bin"
                )

                blob_path.write_bytes(data)

                manifest["files"].append(
                    metadata
                )

            if require_artifact and not any(
                item["kind"] == "artifact"
                for item in manifest["files"]
            ):

                raise ValueError(
                    "No deliverable artifact found"
                )

            write_json(
                staging / "manifest.json",
                manifest,
            )

        return manifest

    # --------------------------------------------------
    # 查询历史任务
    # --------------------------------------------------

    def get_manifest(
        self,
        user_id,
        thread_id,
        task_id,
    ):

        validate_file_id(task_id)

        folder = (
            self._thread_dir(
                user_id,
                thread_id,
            )
            / "tasks"
            / task_id
        )

        manifest = read_json(
            folder / "manifest.json"
        )

        if (
            manifest["task_id"] != task_id
            or manifest["user_id"] != user_id
            or manifest["thread_id"] != thread_id
        ):

            raise ValueError("Task scope mismatch")

        return manifest

    # --------------------------------------------------
    # 获取指定类型的历史文件
    # --------------------------------------------------

    def _read_task_file(
        self,
        user_id,
        thread_id,
        task_id,
        file_id,
        kind,
    ):

        validate_file_id(file_id)

        manifest = self.get_manifest(
            user_id,
            thread_id,
            task_id,
        )

        metadata = next(

            (
                item
                for item in manifest["files"]
                if (
                    item["file_id"] == file_id
                    and item["kind"] == kind
                )
            ),

            None,
        )

        if metadata is None:

            raise FileNotFoundError(
                "File not found in task"
            )

        blob_path = (

            self._thread_dir(
                user_id,
                thread_id,
            )

            / "tasks"

            / task_id

            / "blobs"

            / f"{file_id}.bin"
        )

        data = read_verified_file(
            blob_path,
            metadata,
        )

        return metadata, data

    def read_artifact(
        self,
        user_id,
        thread_id,
        task_id,
        file_id,
    ):

        return self._read_task_file(
            user_id,
            thread_id,
            task_id,
            file_id,
            "artifact",
        )

    def read_snapshot(
        self,
        user_id,
        thread_id,
        task_id,
        file_id,
    ):

        return self._read_task_file(
            user_id,
            thread_id,
            task_id,
            file_id,
            "snapshot",
        )

    def list_artifacts(
        self,
        user_id,
        thread_id,
        task_id,
    ):

        manifest = self.get_manifest(
            user_id,
            thread_id,
            task_id,
        )

        return [
            item
            for item in manifest["files"]
            if item["kind"] == "artifact"
        ]
