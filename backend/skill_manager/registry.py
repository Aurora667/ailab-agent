
"""AILab 技能注册与安装管理。"""

import re
from pathlib import Path
import shutil
import stat
import yaml

from .config import (
    SKILL_LIBRARY_DIR,
    MAX_SKILL_BYTES,
    MAX_SKILL_NAME_LENGTH,
    MAX_SKILL_DESCRIPTION_LENGTH,
)


SKILL_NAME_PATTERN = re.compile(
    r"[a-z0-9]+(?:-[a-z0-9]+)*"
)

WINDOWS_RESERVED_NAMES = {
    "con", "prn", "aux", "nul",
    *[f"com{i}" for i in range(1, 10)],
    *[f"lpt{i}" for i in range(1, 10)],
}


# ==================================================
# 1. 初始化技能目录
# ==================================================

def ensure_skill_library() -> Path:

    SKILL_LIBRARY_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    return SKILL_LIBRARY_DIR.resolve()


# ==================================================
# 2. 解析 SKILL.md
# ==================================================

def parse_skill(content: str) -> dict:

    content = content.removeprefix("\ufeff")

    if len(content.encode("utf-8")) > MAX_SKILL_BYTES:
        raise ValueError("Skill file is too large.")

    lines = content.splitlines()

    if not lines or lines[0].strip() != "---":
        raise ValueError(
            "SKILL.md must contain YAML frontmatter."
        )

    end = next(
        (
            i for i in range(1, len(lines))
            if lines[i].strip() == "---"
        ),
        None,
    )

    if end is None:
        raise ValueError(
            "Unclosed YAML frontmatter."
        )

    try:

        metadata = yaml.safe_load(
            "\n".join(lines[1:end])
        )

    except yaml.YAMLError as exc:

        raise ValueError(
            "Invalid YAML frontmatter."
        ) from exc

    if not isinstance(metadata, dict):
        raise ValueError("Invalid skill metadata.")

    name = metadata.get("name")

    description = metadata.get("description")

    if (
        not isinstance(name, str)
        or len(name) > MAX_SKILL_NAME_LENGTH
        or not SKILL_NAME_PATTERN.fullmatch(name)
        or name in WINDOWS_RESERVED_NAMES
    ):
        raise ValueError("Invalid skill name.")

    if (
        not isinstance(description, str)
        or not description.strip()
        or len(description) > MAX_SKILL_DESCRIPTION_LENGTH
    ):
        raise ValueError(
            "Invalid skill description."
        )

    body = "\n".join(
        lines[end + 1:]
    ).strip()

    if not body:
        raise ValueError(
            "Skill instructions cannot be empty."
        )

    # V1 只保留基础字段，不接受导入文件授予工具权限
    return {
        "name": name,
        "description": description.strip(),
        "body": body,
    }


# ==================================================
# 3. 安装 Skill
# ==================================================

def install_skill(content: str) -> dict:

    skill = parse_skill(content)

    root = ensure_skill_library()

    skill_dir = root / skill["name"]

    if skill_dir.resolve().parent != root:
        raise ValueError("Invalid skill path.")

    # 使用规范化后的 frontmatter
    # 不直接保留上传者声明的工具授权
    header = yaml.safe_dump(
        {
            "name": skill["name"],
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
    )

    if len(normalized_content.encode("utf-8")) > MAX_SKILL_BYTES:
        raise ValueError("Skill file is too large.")

    # 不允许覆盖已有同名技能
    skill_dir.mkdir(exist_ok=False)

    skill_path = skill_dir / "SKILL.md"

    try:

        skill_path.write_text(
            normalized_content,
            encoding="utf-8",
        )

    except Exception:

        skill_path.unlink(missing_ok=True)
        skill_dir.rmdir()
        raise

    return {
        "name": skill["name"],
        "description": skill["description"],
        "installed": True,
    }


# ==================================================
# 4. 查看已安装技能
# ==================================================

def list_skills() -> list[dict]:

    root = ensure_skill_library()

    results = []

    for skill_dir in sorted(root.iterdir()):

        if (
            not skill_dir.is_dir()
            or skill_dir.is_symlink()
            or skill_dir.resolve().parent != root
        ):
            continue

        skill_path = skill_dir / "SKILL.md"

        if (
            not skill_path.is_file()
            or skill_path.is_symlink()
            or skill_path.stat().st_size > MAX_SKILL_BYTES
        ):
            continue

        try:

            content = skill_path.read_text(
                encoding="utf-8"
            )

            skill = parse_skill(content)

        except (ValueError, OSError):
            continue

        if skill["name"] != skill_dir.name:
            continue

        results.append({
            "name": skill["name"],
            "description": skill["description"],
            "installed": True,
        })

    return results

# ==================================================
# 5. 删除已安装技能
# ==================================================

def delete_skill(name: str) -> dict:
    """删除指定 Skill 及其全部附属资源。"""

    # --------------------------------------------------
    # 1. 校验技能名称
    # --------------------------------------------------

    if (
        not isinstance(name, str)
        or len(name) > MAX_SKILL_NAME_LENGTH
        or not SKILL_NAME_PATTERN.fullmatch(name)
        or name in WINDOWS_RESERVED_NAMES
    ):
        raise ValueError("Invalid skill name.")

    # --------------------------------------------------
    # 2. 定位技能目录
    # --------------------------------------------------

    root = ensure_skill_library()

    skill_dir = root / name

    # 拒绝符号链接
    if skill_dir.is_symlink():
        raise ValueError("Unsafe skill directory.")

    if not skill_dir.exists():
        raise FileNotFoundError(
            f"Skill not found: {name}"
        )

    if not skill_dir.is_dir():
        raise ValueError("Invalid skill directory.")

    # 拒绝 Windows Junction 等重解析点
    attributes = getattr(
        skill_dir.lstat(),
        "st_file_attributes",
        0,
    )

    if attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Unsafe skill directory.")

    # 确保只能删除技能库中的指定子目录
    if skill_dir.resolve() != root / name:
        raise ValueError("Unsafe skill path.")

    # --------------------------------------------------
    # 3. 确认它确实是一个 Skill
    # --------------------------------------------------

    skill_path = skill_dir / "SKILL.md"

    if (
        not skill_path.is_file()
        or skill_path.is_symlink()
    ):
        raise ValueError("SKILL.md not found.")

    # --------------------------------------------------
    # 4. 递归删除整个技能目录
    # --------------------------------------------------

    shutil.rmtree(skill_dir)

    return {
        "name": name,
        "deleted": True,
    }