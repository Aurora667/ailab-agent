from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]

PROJECT_DIR = BACKEND_DIR.parent

# 技能持久化目录
SKILL_LIBRARY_DIR = PROJECT_DIR / "skill_library"

# Agent 内部访问技能的虚拟路径
SKILL_VIRTUAL_PATH = "/skills/"

# 单个 SKILL.md 最大允许体积：256 KB
MAX_SKILL_BYTES = 256 * 1024

MAX_SKILL_NAME_LENGTH = 64

MAX_SKILL_DESCRIPTION_LENGTH = 1024

# ==================================================
# Skill Package 配置
# ==================================================

# 技能包最大文件数量
MAX_PACKAGE_FILES = 100

# 单个附属文件最大体积：256 KB
MAX_RESOURCE_BYTES = 256 * 1024

# 技能包解压后的最大总体积：5 MB
MAX_PACKAGE_BYTES = 5 * 1024 * 1024

# ZIP 压缩包最大体积：5 MB
MAX_ZIP_BYTES = 5 * 1024 * 1024

# 当前版本允许导入的文本资源类型
ALLOWED_RESOURCE_SUFFIXES = {
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".csv",
}