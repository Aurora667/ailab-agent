"""Read task scripts and text from inside PTC without projecting binary data."""

import asyncio
from pathlib import PurePosixPath
from typing import Annotated

from langchain_core.tools import tool
from pydantic import Field

from file_manager.storage import validate_virtual_path


TEXT_EXTENSIONS = frozenset({
    ".py", ".js", ".ts", ".txt", ".md", ".csv", ".json", ".yaml", ".yml",
    ".xml", ".html", ".css", ".log", ".ini", ".toml", ".sh", ".ps1",
})


def build_read_text_file(backend):
    @tool("read_text_file")
    async def read_text_file(
        file_path: Annotated[str, Field(description="绝对虚拟路径，例如 /workspace/process.py。")],
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=6000)] = 4000,
    ) -> dict:
        """读取 /workspace 或 /output 内 UTF-8 脚本和文本。返回 text、next_offset（下一页字符偏移）和 total_chars，失败时返回 error。图片、Skill 和原始附件用原生 read_file。"""
        try:
            path = validate_virtual_path(file_path)
            if not path.startswith(("/workspace/", "/output/")) or PurePosixPath(path).suffix.lower() not in TEXT_EXTENSIONS:
                return {"error": "readTextFile only reads task scripts and text in /workspace or /output; use native read_file for other files."}
            response = (await asyncio.to_thread(backend.download_files, [path]))[0]
            if response.error or response.content is None:
                return {"error": response.error or "File content unavailable"}
            text = response.content.decode("utf-8-sig")
            if "\x00" in text:
                return {"error": "Binary content is not supported"}
            end = min(offset + limit, len(text))
            return {"text": text[offset:end], "next_offset": end if end < len(text) else None, "total_chars": len(text)}
        except (ValueError, OSError) as exc:
            return {"error": str(exc)}

    return read_text_file
