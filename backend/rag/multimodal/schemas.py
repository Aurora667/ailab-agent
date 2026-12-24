"""Evidence units produced by the local PDF parser."""

from dataclasses import dataclass, field
from typing import Literal


ChunkKind = Literal["text", "figure", "table", "formula"]


@dataclass
class PdfChunk:
    chunk_id: str
    kind: ChunkKind
    page: int
    section: str
    bbox: tuple[float, float, float, float]
    text: str
    raw_text: str = ""
    label: str | None = None
    caption: str = ""
    context: str = ""
    asset: str | None = None
    rows: list[list[str | None]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source_indices: list[int] = field(default_factory=list)
    raw_html: str = ""
    embedding_route: Literal["text", "multimodal"] = "text"
