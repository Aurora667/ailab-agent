
"""
AILab RAG - Markdown 文档切分器。

功能：
1. Markdown 标题感知切分
2. 保留章节层级
3. 完整段落组合
4. 保留代码块与连续表格
5. 记录原文行号
6. 生成确定性的 Chunk ID
"""

import re

from .config import (
    CHUNK_SIZE,
    CHUNK_OVERLAP,
)

from .schemas import (
    KnowledgeDocument,
    DocumentChunk,
)


# Markdown 标题识别
HEADER_RE = re.compile(
    r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$"
)

# Markdown 围栏代码块识别
FENCE_RE = re.compile(
    r"^ {0,3}(`{3,}|~{3,})(.*)$"
)


def _update_fence(
    line: str,
    fence: str | None
) -> str | None:
    """跟踪当前是否位于围栏代码块内部。"""

    match = FENCE_RE.match(line)

    if not match:
        return fence

    marker, tail = match.groups()

    # 进入代码块
    if fence is None:
        return marker

    # 离开代码块
    if (
        marker[0] == fence[0]
        and len(marker) >= len(fence)
        and not tail.strip()
    ):
        return None

    return fence


def _sections(doc: KnowledgeDocument):
    """根据 Markdown 标题提取各个章节。"""

    headings: list[tuple[int, str]] = []

    start = 0
    fence = None
    lines = doc.body_lines

    for i, line in enumerate(lines):

        # 代码块中的 # 不是 Markdown 标题
        match = (
            HEADER_RE.match(line)
            if fence is None
            else None
        )

        fence = _update_fence(line, fence)

        if match:

            # 返回上一个章节
            yield headings.copy(), start, i

            level = len(match.group(1))

            title = re.sub(
                r"[ \t]+#+$",
                "",
                match.group(2)
            ).strip()

            # 移除同级或更低级的旧标题
            while (
                headings
                and headings[-1][0] >= level
            ):
                headings.pop()

            headings.append(
                (level, title)
            )

            # 新章节正文从标题下一行开始
            start = i + 1

    # 返回最后一个章节
    yield headings.copy(), start, len(lines)


def _blocks(
    lines: tuple[str, ...],
    start: int,
    end: int
):
    """在章节内部识别连续的文本块。"""

    blocks = []

    block_start = None
    fence = None

    for i in range(start, end):

        line = lines[i]

        # 使用空行作为段落边界，
        # 但不切断代码块内部的空行。
        if not line.strip() and fence is None:

            if block_start is not None:

                blocks.append(
                    (block_start, i)
                )

                block_start = None

            continue

        if block_start is None:
            block_start = i

        fence = _update_fence(line, fence)

    if block_start is not None:
        blocks.append(
            (block_start, end)
        )

    return blocks


def chunk_document(
    doc: KnowledgeDocument,
    chunk_size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
) -> list[DocumentChunk]:
    """对单个文档执行标题感知切分。"""

    if not 0 <= overlap < chunk_size:
        raise ValueError(
            "Expected 0 <= overlap < chunk_size."
        )

    lines = doc.body_lines

    chunks = []

    def span_text(start, end):
        """根据行号范围恢复正文。"""

        return "\n".join(
            lines[start:end]
        )

    # 1. 按章节遍历文档
    for headings, start, end in _sections(doc):

        names = [
            name
            for _, name in headings
        ]

        # 避免文档标题重复
        if names and names[0] == doc.title:
            names.pop(0)

        section = (
            " > ".join(names)
            or doc.title
        )

        # 2. 获取完整文本块
        blocks = _blocks(
            lines,
            start,
            end
        )

        if not blocks:
            continue

        # 3. 定义 Chunk 生成逻辑
        def emit(window):

            first = window[0][0]
            last = window[-1][1]

            chunk = DocumentChunk(
                chunk_id=(
                    f"{doc.doc_id}-"
                    f"v{doc.version}-"
                    f"C{len(chunks) + 1:03d}"
                ),
                doc_id=doc.doc_id,
                title=doc.title,
                version=doc.version,
                file_name=doc.file_name,
                source_sha256=doc.source_sha256,
                section=section,
                start_line=(
                    doc.body_start_line + first
                ),
                end_line=(
                    doc.body_start_line + last - 1
                ),
                text=span_text(first, last),
            )

            chunks.append(chunk)

        # 4. 将完整文本块组合为 Chunk
        window = []

        for block in blocks:

            if (
                window
                and len(
                    span_text(
                        window[0][0],
                        block[1]
                    )
                ) > chunk_size
            ):

                # 保存当前 Chunk
                emit(window)

                # 尝试保留完整的尾部段落
                tail = []

                for old in reversed(window):

                    tail_length = len(
                        span_text(
                            old[0],
                            window[-1][1]
                        )
                    )

                    if tail_length > overlap:
                        break

                    tail.insert(0, old)

                # 如果重叠部分导致下一块太长，
                # 则继续减少重叠内容
                while (
                    tail
                    and len(
                        span_text(
                            tail[0][0],
                            block[1]
                        )
                    ) > chunk_size
                ):
                    tail.pop(0)

                window = tail

            window.append(block)

        # 保存当前章节最后一个 Chunk
        if window:
            emit(window)

    return chunks


def chunk_documents(
    documents: list[KnowledgeDocument]
) -> list[DocumentChunk]:
    """批量切分多个文档。"""

    return [
        chunk
        for doc in documents
        for chunk in chunk_document(doc)
    ]