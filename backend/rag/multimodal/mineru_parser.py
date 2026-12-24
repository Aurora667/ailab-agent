"""Convert MinerU 2.7.x content-list output to inspectable RAG chunks."""

from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import textwrap

import pymupdf

from .schemas import PdfChunk


class TableRows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []
        elif tag == "br" and self.cell is not None:
            self.cell.append("\n")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append("".join(self.cell).strip())
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def run_mineru(pdf: Path, output: Path, executable: str | None = None,
               device: str = "cpu", language: str = "en", model_source: str = "modelscope") -> Path:
    local_root = Path(__file__).parent / "output"
    local = local_root / "mineru-venv/Scripts/mineru.exe"
    executable = executable or os.getenv("MINERU_EXECUTABLE") or (str(local) if local.is_file() else "mineru")
    raw = output / "mineru_raw"
    raw.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="run-", dir=raw))
    env = os.environ.copy()
    env.setdefault("MODELSCOPE_CACHE", str(local_root / "model-cache"))
    env.setdefault("HF_HOME", str(local_root / "hf-cache"))
    env.setdefault("YOLO_CONFIG_DIR", str(local_root / "yolo-config"))
    subprocess.run([executable, "-p", str(pdf.resolve()), "-o", str(run_dir.resolve()),
                    "-b", "pipeline", "-m", "auto", "-l", language,
                    "-d", device, "--source", model_source, "-f", "true", "-t", "true"], check=True, env=env)
    lists = list(run_dir.rglob("*_content_list.json"))
    if len(lists) != 1:
        raise RuntimeError(f"Expected one MinerU content list, found {len(lists)} in {run_dir}")
    return lists[0]


def combine(values) -> str:
    if isinstance(values, str):
        return values.strip()
    return "\n".join(str(value).strip() for value in (values or []) if str(value).strip())


def import_content(pdf: Path, content_list: Path, output: Path, max_chars: int = 1000) -> dict:
    if max_chars < 100:
        raise ValueError("max_chars must be at least 100")
    blocks = json.loads(content_list.read_text(encoding="utf-8"))
    if not isinstance(blocks, list):
        raise ValueError("Expected MinerU flat *_content_list.json")
    output.mkdir(parents=True, exist_ok=True)
    for folder in ("pages", "assets"):
        (output / folder).mkdir(exist_ok=True)
    digest = sha256(pdf.read_bytes()).hexdigest()
    doc_id = f"pdf-{digest[:12]}"
    chunks = []
    pages = []
    counters = Counter()
    section_stack = []
    title = pdf.stem
    skipped = Counter()

    with pymupdf.open(pdf) as doc:
        for page in doc:
            number = page.number + 1
            preview = f"pages/page-{number:03d}.png"
            page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False).save(output / preview)
            pages.append({"page": number, "width": page.rect.width, "height": page.rect.height,
                          "preview": preview, "warnings": []})

        def add(kind, page_idx, box, body, index, **kwargs):
            key = (page_idx, kind)
            counters[key] += 1
            ident = f"{doc_id}-p{page_idx + 1:03d}-{kind}-{counters[key]:03d}"
            chunk = PdfChunk(ident, kind, page_idx + 1, " > ".join(t for _, t in section_stack),
                             box, body, source_indices=[index], **kwargs)
            chunks.append(chunk)
            return chunk

        for index, block in enumerate(blocks):
            kind = block["type"]
            page_idx = int(block["page_idx"])
            if not 0 <= page_idx < len(doc):
                raise ValueError(f"Invalid MinerU page index {page_idx}")
            page = doc[page_idx]
            bbox = block.get("bbox")
            box = tuple(round(v * scale / 1000, 2) for v, scale in zip(bbox, [page.rect.width, page.rect.height] * 2)) if bbox else (0, 0, 0, 0)
            body = combine(block.get("text"))
            if kind in ("text", "code", "list"):
                if not body:
                    continue
                level = block.get("text_level") or 0
                if level:
                    if not section_stack and page_idx == 0:
                        title = body
                    section_stack = [(n, t) for n, t in section_stack if n < level]
                    section_stack.append((level, body))
                for piece in textwrap.wrap(body, width=max_chars, break_long_words=False, break_on_hyphens=False, replace_whitespace=False):
                    add("text", page_idx, box, piece, index, raw_text=body)
                continue
            if kind not in ("image", "table", "equation", "chart"):
                skipped[kind] += 1
                continue
            chunk_kind = {"image": "figure", "chart": "figure", "table": "table", "equation": "formula"}[kind]
            caption = combine(block.get(f"{kind}_caption"))
            footnote = combine(block.get(f"{kind}_footnote"))
            html = block.get("table_body", "") or ""
            rows = TableRows()
            if html:
                rows.feed(html)
            if chunk_kind == "table":
                body = "\n".join(filter(None, [caption, "\n".join(" | ".join(row) for row in rows.rows), footnote]))
            elif chunk_kind == "figure":
                body = "\n".join(filter(None, [caption, footnote]))
            chunk = add(chunk_kind, page_idx, box, body, index, caption=caption, raw_text=body,
                        raw_html=html, rows=rows.rows, context=footnote,
                        label=caption.split(":", 1)[0][:80] if caption else None)
            img = block.get("img_path")
            if img:
                source = (content_list.parent / img).resolve()
                if not source.is_relative_to(content_list.parent.resolve()):
                    raise ValueError(f"Invalid MinerU asset path: {img}")
                if source.is_file():
                    chunk.asset = f"assets/{chunk.chunk_id}{source.suffix.lower()}"
                    shutil.copy2(source, output / chunk.asset)
            if not chunk.asset and bbox:
                clip = pymupdf.Rect(box) & page.rect
                if not clip.is_empty:
                    chunk.asset = f"assets/{chunk.chunk_id}.png"
                    page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=clip, alpha=False).save(output / chunk.asset)
                    chunk.warnings.append("MinerU 原图缺失，已使用其 bbox 裁剪 PDF")
            if chunk_kind == "figure" or not body.strip() or (chunk_kind == "table" and not rows.rows):
                if not chunk.asset:
                    raise ValueError(f"Missing image for {chunk.chunk_id}")
                chunk.embedding_route = "multimodal"
            if chunk_kind == "formula" and not body:
                chunk.warnings.append("MinerU 未识别 LaTeX，使用公式图像向量化")

    if not chunks:
        raise ValueError("MinerU returned no usable content")
    manifest = {"doc_id": doc_id, "source_sha256": digest, "source_file": pdf.name, "title": title,
                "parser": "mineru-content-list-v1", "mineru_content_list": str(content_list.resolve()),
                "max_text_chunk_chars": max_chars, "pages": pages, "skipped_types": dict(skipped),
                "chunks": [asdict(chunk) for chunk in chunks], "counts": dict(Counter(c.kind for c in chunks))}
    (output / "chunks.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
