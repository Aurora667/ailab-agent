"""Export and restore Workspace Sandbox files."""

import json
import shlex

from file_manager.storage import (
    WorkspaceFileStore,
    EXPORT_ROOTS,
    SNAPSHOT_ROOTS,
    MAX_TASK_FILES,
    MAX_TASK_BYTES,
    MAX_FILE_BYTES,
    validate_virtual_path,
)


# ==================================================
# 1. 容器内部文件发现
# ==================================================

INVENTORY_SCRIPT = f"""
import json
import os
import stat

roots = {EXPORT_ROOTS!r}

files = []

total_size = 0

def on_error(exc):
    raise exc

for root in roots:

    if not stat.S_ISDIR(os.lstat(root).st_mode):

        raise ValueError("Invalid export root")

    for directory, dirs, names in os.walk(
        root,
        followlinks=False,
        onerror=on_error,
    ):

        dirs.sort()
        names.sort()

        for dirname in dirs:

            path = os.path.join(
                directory,
                dirname,
            )

            info = os.lstat(path)

            if not stat.S_ISDIR(info.st_mode):

                raise ValueError(
                    "Invalid directory or symlink"
                )

        for filename in names:

            path = os.path.join(
                directory,
                filename,
            )

            info = os.lstat(path)

            if not stat.S_ISREG(info.st_mode):

                raise ValueError(
                    "Non-regular file rejected"
                )

            if len(path) > 1024:

                raise ValueError(
                    "Path exceeds limit"
                )

            if info.st_size > {MAX_FILE_BYTES}:

                raise ValueError(
                    "File exceeds limit"
                )

            total_size += info.st_size

            files.append({{
                "path": path,
                "size_bytes": info.st_size,
            }})

            if len(files) > {MAX_TASK_FILES}:

                raise ValueError(
                    "Too many files"
                )

            if total_size > {MAX_TASK_BYTES}:

                raise ValueError(
                    "Task size exceeds limit"
                )

print(
    json.dumps(
        files,
        ensure_ascii=False,
    )
)
"""


# ==================================================
# 2. 获取任务文件清单
# ==================================================

def discover_files(
    backend,
    *,
    allow_empty=False,
):

    local_discovery = getattr(
        backend,
        "discover_files",
        None,
    )

    if callable(local_discovery):

        # Local Runtime: direct filesystem access.
        inventory = local_discovery()

    else:

        # Docker: preserve original implementation.
        command = (
            "python -c "
            + shlex.quote(INVENTORY_SCRIPT)
        )

        response = backend.execute(command)

        if (
            response.exit_code != 0
            or response.truncated
        ):

            raise RuntimeError(
                "Sandbox inventory failed: "
                + response.output[:1000]
            )

        inventory = json.loads(
            response.output
        )

    min_files = 0 if allow_empty else 1

    if (
        not isinstance(inventory, list)
        or not min_files <= len(inventory) <= MAX_TASK_FILES
    ):

        raise ValueError(
            "Invalid sandbox inventory"
        )

    return inventory

# ==================================================
# 3. 导出完整任务
# ==================================================

def export_task(
    backend,
    store: WorkspaceFileStore,
    *,
    user_id,
    thread_id,
    source_upload_ids=None,
    source_artifact=None,
    restored_from=None,
    require_artifact=True,
    task_id=None,
    conclusion=None,
):

    inventory = discover_files(
        backend,
        allow_empty=not require_artifact,
    )

    files = []

    seen = set()

    total_size = 0

    for item in inventory:

        path = validate_virtual_path(
            item["path"]
        )

        expected_size = item["size_bytes"]

        if (
            path in seen
            or type(expected_size) is not int
            or not 0 <= expected_size <= MAX_FILE_BYTES
        ):

            raise ValueError(
                "Invalid inventory item"
            )

        seen.add(path)

        total_size += expected_size

        if total_size > MAX_TASK_BYTES:

            raise ValueError(
                "Task export quota exceeded"
            )

        response = backend.download_files([
            path,
        ])[0]

        if (
            response.error is not None
            or response.content is None
        ):

            raise RuntimeError(

                f"Export failed: {path}: "

                f"{response.error}"
            )

        if len(response.content) != expected_size:

            raise ValueError(
                f"File size changed: {path}"
            )

        files.append((
            path,
            response.content,
        ))

    # 完整读取后才提交持久化任务
    manifest = store.save_task(
        user_id,
        thread_id,
        files,
        source_upload_ids=source_upload_ids,
        source_artifact=source_artifact,
        restored_from=restored_from,
        require_artifact=require_artifact,
        task_id=task_id,
        conclusion=conclusion,
    )

    return manifest


# ==================================================
# 4. 恢复指定历史文件
# ==================================================

def restore_snapshot(
    backend,
    store: WorkspaceFileStore,
    *,
    user_id,
    thread_id,
    task_id,
    paths,
):

    manifest = store.get_manifest(

        user_id,

        thread_id,

        task_id,
    )

    snapshots = {

        item["virtual_path"]: item

        for item in manifest["files"]

        if item["kind"] == "snapshot"
    }

    if (
        len(paths) != len(set(paths))
        or len(paths) > MAX_TASK_FILES
    ):

        raise ValueError(
            "Invalid restore selection"
        )

    files = []

    for path in paths:

        validate_virtual_path(path)

        if not any(

            path.startswith(root + "/")

            for root in SNAPSHOT_ROOTS
        ):

            raise ValueError(
                "Only internal snapshots can be restored"
            )

        if path not in snapshots:

            raise FileNotFoundError(path)

        metadata = snapshots[path]

        _, content = store.read_snapshot(

            user_id,

            thread_id,

            task_id,

            metadata["file_id"],
        )

        files.append((
            path,
            content,
        ))

    # 所有文件先经过 SHA256 校验，
    # 然后才写入新容器
    if files:

        responses = backend.upload_files(
            files
        )

        if len(responses) != len(files):

            raise RuntimeError(
                "Incomplete restore response"
            )

        for (path, content), response in zip(
            files,
            responses,
        ):

            if (
                response.error is not None
                or response.path != path
            ):

                raise RuntimeError(

                    f"Restore failed: {path}: "

                    f"{response.error}"
                )

            # 验证恢复后的实际文件内容
            downloaded = backend.download_files([
                path,
            ])[0]

            if (
                downloaded.error is not None
                or downloaded.content != content
            ):

                raise RuntimeError(
                    f"Restore verification failed: {path}"
                )

    return list(paths)
