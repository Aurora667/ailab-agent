
"""
AILab RAG - Markdown 文档加载器。

功能：
1. 扫描 Markdown 文件
2. 解析 YAML Front Matter
3. 校验文档元数据
4. 计算文件 SHA-256
5. 保留原文行号
"""

import hashlib
import re
from pathlib import Path

import yaml

from .config import DOCUMENTS_DIR
from .schemas import KnowledgeDocument


REQUIRED_FIELDS = (
    "doc_id",
    "title",
    "version",
    "department",
    "status",
    "classification",
    "effective_date",
)


def load_document(path: Path) -> KnowledgeDocument:
    """加载单个 Markdown 文档。"""

    # 1. 读取原始文件
    raw = path.read_bytes()

    lines = raw.decode("utf-8-sig").splitlines()

    # 2. 检查 YAML Front Matter
    if not lines or lines[0].strip() != "---":
        raise ValueError(
            f"Missing YAML front matter: {path.name}"
        )

    # 3. 查找 YAML 结束位置
    try:
        end = next(
            i for i in range(1, len(lines))
            if lines[i].strip() == "---"
        )

    except StopIteration:
        raise ValueError(
            f"Unclosed YAML front matter: {path.name}"
        ) from None

    # 4. 解析 YAML 元数据
    metadata = yaml.safe_load(
        "\n".join(lines[1:end])
    )

    if not isinstance(metadata, dict):
        raise ValueError(
            f"Invalid YAML metadata: {path.name}"
        )

    # 5. 校验必需字段
    missing = [
        key for key in REQUIRED_FIELDS
        if metadata.get(key) is None
        or not str(metadata[key]).strip()
    ]

    if missing:
        raise ValueError(
            f"Missing fields {missing}: {path.name}"
        )

    fields = {
        key: str(metadata[key]).strip()
        for key in REQUIRED_FIELDS
    }

    # 限制 ID 和版本号的字符范围
    for key in ("doc_id", "version"):
        if not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_.-]*",
            fields[key]
        ):
            raise ValueError(
                f"Invalid {key}: {path.name}"
            )

    # 6. 提取正文
    body = tuple(lines[end + 1:])

    if not any(line.strip() for line in body):
        raise ValueError(
            f"Empty document body: {path.name}"
        )

    # 7. 构建文档对象
    return KnowledgeDocument(
        **fields,
        file_name=path.name,
        source_sha256=hashlib.sha256(raw).hexdigest(),
        body_lines=body,
        body_start_line=end + 2,
    )


def load_documents(
    directory: Path = DOCUMENTS_DIR
) -> list[KnowledgeDocument]:
    """加载指定目录下的全部 Markdown 文档。"""

    if not directory.is_dir():
        raise FileNotFoundError(directory)

    paths = sorted(directory.glob("*.md"))

    documents = [
        load_document(path)
        for path in paths
    ]

    if not documents:
        raise ValueError(
            f"No Markdown documents: {directory}"
        )

    # 检查文档 ID 是否重复
    ids = [
        doc.doc_id
        for doc in documents
    ]

    if len(ids) != len(set(ids)):
        raise ValueError(
            "Duplicate doc_id in knowledge base."
        )

    return documents