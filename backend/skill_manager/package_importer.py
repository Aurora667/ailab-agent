"""
AILab Skill Package Importer

负责：
1. 技能文件夹导入
2. ZIP 技能包导入
3. 文件路径安全校验
4. SKILL.md 元数据识别
5. 附属资源持久化
6. 重复安装检测
"""

import io
import re
import stat
import tempfile
import zipfile

from pathlib import Path

import yaml

from .config import (
    MAX_SKILL_BYTES,
    MAX_PACKAGE_FILES,
    MAX_RESOURCE_BYTES,
    MAX_PACKAGE_BYTES,
    MAX_ZIP_BYTES,
    ALLOWED_RESOURCE_SUFFIXES,
)

from .registry import (
    parse_skill,
    ensure_skill_library,
    WINDOWS_RESERVED_NAMES,
)


# ==================================================
# 1. 相对路径安全校验
# ==================================================

def validate_path(path: str) -> tuple[str, ...]:

    if not isinstance(path, str) or not path:
        raise ValueError("Empty file path.")

    if len(path) > 140:
        raise ValueError("File path is too long.")

    # 禁止绝对路径及反斜杠
    if "\\" in path or path.startswith("/"):
        raise ValueError(f"Unsafe path: {path}")

    parts = tuple(path.split("/"))

    if len(parts) > 10:
        raise ValueError("Directory nesting is too deep.")

    for part in parts:

        # 当前版本使用可移植的 ASCII 文件名
        if not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}",
            part,
        ):
            raise ValueError(f"Invalid path: {path}")

        if part.endswith("."):
            raise ValueError(f"Invalid path: {path}")

        # 防止 Windows 保留设备名
        stem = part.split(".")[0].lower()

        if stem in WINDOWS_RESERVED_NAMES:
            raise ValueError(f"Reserved path: {path}")

        # 暂时不支持脚本目录
        if part.lower() == "scripts":
            raise ValueError(
                "Script directories are not supported yet."
            )

    return parts


# ==================================================
# 2. 校验完整文件集合
# ==================================================

def validate_files(
    files: list[tuple[str, bytes]],
) -> dict[str, bytes]:

    if not files:
        raise ValueError("Skill package is empty.")

    if len(files) > MAX_PACKAGE_FILES:
        raise ValueError("Too many files.")

    total_size = 0

    result = {}

    # Windows 文件系统不区分大小写
    seen_paths = set()

    path_spellings = {}

    for path, data in files:

        parts = validate_path(path)

        normalized = "/".join(parts)

        key = normalized.casefold()

        if key in seen_paths:
            raise ValueError(
                f"Duplicate file path: {path}"
            )

        seen_paths.add(key)

        # 检查目录和文件名称的大小写冲突
        for index in range(1, len(parts) + 1):

            prefix = "/".join(parts[:index])

            old = path_spellings.setdefault(
                prefix.casefold(),
                prefix,
            )

            if old != prefix:
                raise ValueError(
                    f"Conflicting path: {path}"
                )

        # 检查文件类型
        suffix = Path(parts[-1]).suffix.lower()

        if suffix not in ALLOWED_RESOURCE_SUFFIXES:
            raise ValueError(
                f"Unsupported file type: {path}"
            )

        # 检查单个文件大小
        if len(data) > MAX_RESOURCE_BYTES:
            raise ValueError(
                f"Resource is too large: {path}"
            )

        total_size += len(data)

        # 检查技能包总体积
        if total_size > MAX_PACKAGE_BYTES:
            raise ValueError("Skill package is too large.")

        # 检查 UTF-8 编码
        try:

            decoded = data.decode("utf-8-sig")

        except UnicodeDecodeError as exc:

            raise ValueError(
                f"Resource must be UTF-8: {path}"
            ) from exc

        if "\x00" in decoded:
            raise ValueError(
                f"Invalid text resource: {path}"
            )

        result[normalized] = decoded.encode("utf-8")

    # 防止同一个路径既是目录又是文件
    for path in seen_paths:

        parts = path.split("/")

        for index in range(1, len(parts)):

            parent = "/".join(parts[:index])

            if parent in seen_paths:
                raise ValueError(
                    f"File/directory conflict: {path}"
                )

    return result


# ==================================================
# 3. 识别 Skill 根目录
# ==================================================

def resolve_skill_root(
    files: dict[str, bytes],
    allow_flat: bool = False,
) -> tuple[str | None, dict[str, bytes]]:

    # 查找技能入口文件
    skill_paths = [
        path
        for path in files
        if path.split("/")[-1].casefold() == "skill.md"
    ]

    # 当前版本每次只安装一个 Skill
    if len(skill_paths) != 1:
        raise ValueError(
            "Package must contain exactly one SKILL.md."
        )

    skill_path = skill_paths[0]

    # ZIP 可以直接在压缩包根目录包含 SKILL.md
    if skill_path == "SKILL.md" and allow_flat:

        return None, files

    parts = skill_path.split("/")

    if len(parts) != 2 or parts[-1] != "SKILL.md":
        raise ValueError(
            "SKILL.md must be at the skill root."
        )

    root_name = parts[0]

    prefix = root_name + "/"

    relative_files = {}

    # 删除外层目录名称，保留内部相对路径
    for path, data in files.items():

        if not path.startswith(prefix):
            raise ValueError(
                "Package contains files outside the skill root."
            )

        relative_path = path[len(prefix):]

        relative_files[relative_path] = data

    return root_name, relative_files


# ==================================================
# 4. 统一安装逻辑
# ==================================================

def install_package_files(
    files: list[tuple[str, bytes]],
    allow_flat: bool = False,
) -> dict:

    # 校验文件集合
    checked_files = validate_files(files)

    # 定位技能根目录
    root_name, relative_files = resolve_skill_root(
        checked_files,
        allow_flat=allow_flat,
    )

    # 读取 SKILL.md
    content = relative_files["SKILL.md"].decode("utf-8")

    content = content.lstrip()

    # 复用之前的 YAML 解析器
    skill = parse_skill(content)

    name = skill["name"]

    # 目录名必须与 YAML name 保持一致
    if root_name is not None and root_name != name:
        raise ValueError(
            "Skill directory name must match YAML name."
        )

    # 重新生成标准化 YAML
    # 不允许上传者自行声明工具执行权限
    header = yaml.safe_dump(
        {
            "name": name,
            "description": skill["description"],
        },
        allow_unicode=True,
        sort_keys=False,
    )

    normalized_content = (
        "---\n"
        + header
        + "---\n\n"
        + skill["body"]
        + "\n"
    ).encode("utf-8")

    if len(normalized_content) > MAX_SKILL_BYTES:
        raise ValueError("SKILL.md is too large.")

    relative_files["SKILL.md"] = normalized_content

    if sum(map(len, relative_files.values())) > MAX_PACKAGE_BYTES:
        raise ValueError("Skill package is too large.")

    # ----------------------------------------------
    # 检查目标安装路径
    # ----------------------------------------------

    root = ensure_skill_library()

    target = root / name

    # 禁止覆盖已有技能
    if target.exists() or target.is_symlink():
        raise FileExistsError(
            f"Skill already exists: {name}"
        )

    # ----------------------------------------------
    # 在临时目录中准备完整技能包
    # ----------------------------------------------

    with tempfile.TemporaryDirectory(
        prefix="skill-import-",
        dir=root.parent,
    ) as temp_dir:

        staging = Path(temp_dir) / name

        staging.mkdir()

        for path, data in relative_files.items():

            destination = staging.joinpath(
                *path.split("/")
            )

            destination.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            destination.write_bytes(data)

        # 再次检查同名安装冲突
        if target.exists() or target.is_symlink():
            raise FileExistsError(
                f"Skill already exists: {name}"
            )

        # 全部文件准备成功后，再移动到正式目录
        # 当前 Windows 环境下不会覆盖已存在的目标目录
        staging.rename(target)

    return {
        "name": name,
        "description": skill["description"],
        "installed": True,
        "file_count": len(relative_files),
        "files": sorted(relative_files),
    }


# ==================================================
# 5. 文件夹安装入口
# ==================================================

def install_folder(
    files: list[tuple[str, bytes]],
) -> dict:

    return install_package_files(
        files,
        allow_flat=False,
    )


# ==================================================
# 6. ZIP 安装入口
# ==================================================

def install_zip(data: bytes) -> dict:

    if not data or len(data) > MAX_ZIP_BYTES:
        raise ValueError("Invalid ZIP size.")

    files = []

    total_size = 0

    try:

        with zipfile.ZipFile(io.BytesIO(data)) as archive:

            entries = archive.infolist()

            if len(entries) > MAX_PACKAGE_FILES * 2:
                raise ValueError("Too many ZIP entries.")

            for entry in entries:

                # 获取 ZIP 中的原始文件路径
                raw_path = entry.orig_filename

                # 防止空字节截断文件名
                if "\x00" in raw_path:
                    raise ValueError("Invalid ZIP filename.")

                # 兼容 Windows 和 Linux 路径分隔符
                normalized_path = raw_path.replace("\\", "/")

                # 判断是否为目录
                is_directory = normalized_path.endswith("/")

                path = (
                    normalized_path[:-1]
                    if is_directory
                    else normalized_path
                )

                # 规范化后再执行完整的安全校验
                validate_path(path)

                # 拒绝符号链接和特殊文件
                mode = entry.external_attr >> 16

                file_type = stat.S_IFMT(mode)

                if file_type not in (
                    0,
                    stat.S_IFREG,
                    stat.S_IFDIR,
                ):
                    raise ValueError(
                        "ZIP links or special files are forbidden."
                    )

                # 不支持加密 ZIP
                if entry.flag_bits & 1:
                    raise ValueError(
                        "Encrypted ZIP files are not supported."
                    )

                if is_directory:
                    continue

                if entry.file_size > MAX_RESOURCE_BYTES:
                    raise ValueError(
                        f"ZIP resource too large: {path}"
                    )

                total_size += entry.file_size

                if total_size > MAX_PACKAGE_BYTES:
                    raise ValueError(
                        "ZIP uncompressed size exceeds limit."
                    )

                if len(files) >= MAX_PACKAGE_FILES:
                    raise ValueError("Too many files.")

                # 不直接使用 extractall()
                # 限制实际读取的数据量
                with archive.open(entry) as file:

                    content = file.read(
                        MAX_RESOURCE_BYTES + 1
                    )

                if (
                    len(content) > MAX_RESOURCE_BYTES
                    or len(content) != entry.file_size
                ):
                    raise ValueError(
                        "Invalid ZIP resource size."
                    )

                files.append((path, content))

    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        RuntimeError,
        NotImplementedError,
        EOFError,
    ) as exc:

        raise ValueError(
            "Invalid or unsupported ZIP archive."
        ) from exc

    return install_package_files(
        files,
        allow_flat=True,
    )