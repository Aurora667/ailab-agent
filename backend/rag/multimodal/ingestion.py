"""Register parsed PDFs and migrate all Markdown/PDF chunks to one index."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil

from ..text.function_01_document_loader import load_documents
from ..text.function_02_chunker import chunk_documents
from ..text.schemas import DocumentChunk
from .config import PDF_DOCUMENTS_DIR
from .embeddings import MultimodalEmbedding, embed_manifest
from .vector_store import MultimodalVectorStore


def register_pdf(pdf: Path, manifest_path: Path) -> Path:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    digest = sha256(pdf.read_bytes()).hexdigest()
    doc_id = f"pdf-{digest[:12]}"
    if manifest["source_sha256"] != digest or manifest["doc_id"] != doc_id:
        raise ValueError("PDF does not match its MinerU manifest")
    if pdf.suffix.lower() != ".pdf" or manifest["source_file"] != pdf.name:
        raise ValueError("PDF source filename mismatch")
    target = PDF_DOCUMENTS_DIR / doc_id
    assets = target / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pdf, target / pdf.name)
    for chunk in manifest["chunks"]:
        if not chunk.get("asset"):
            continue
        source = (manifest_path.parent / chunk["asset"]).resolve()
        if source.parent != (manifest_path.parent / "assets").resolve():
            raise ValueError("Unexpected PDF asset path")
        shutil.copy2(source, assets / source.name)
    # Publish the manifest once its original file and assets have been copied.
    pending = target / "chunks.json.tmp"
    pending.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    pending.replace(target / "chunks.json")
    return target


def load_pdf_chunks(folder: Path) -> tuple[dict, list[DocumentChunk]]:
    manifest = json.loads((folder / "chunks.json").read_text(encoding="utf-8"))
    if manifest["doc_id"] != folder.name or not re.fullmatch(r"pdf-[0-9a-f]{12}", folder.name):
        raise ValueError("Invalid registered PDF identifier")
    chunks = []
    for item in manifest["chunks"]:
        chunks.append(DocumentChunk(
            chunk_id=item["chunk_id"], doc_id=manifest["doc_id"], title=manifest["title"],
            version="1", file_name=manifest["source_file"], source_sha256=manifest["source_sha256"],
            section=item["section"], start_line=0, end_line=0, text=item["text"],
            content_type=item["kind"], page=item["page"],
            asset_name=Path(item["asset"]).name if item.get("asset") else "",
        ))
    return manifest, chunks


def ingest() -> None:
    chunks = chunk_documents(load_documents())
    print(f"Markdown chunks: {len(chunks)}", flush=True)
    embedding = MultimodalEmbedding()
    try:
        vectors = embedding.embed_many([(chunk.embedding_text, None) for chunk in chunks])
    finally:
        embedding.close()
    print(f"Markdown vectors: {len(vectors)}", flush=True)
    for folder in sorted(PDF_DOCUMENTS_DIR.glob("pdf-*/")):
        if not (folder / "chunks.json").is_file():
            continue
        manifest, pdf_chunks = load_pdf_chunks(folder)
        result = embed_manifest(manifest, folder)
        vectors.extend(item["vector"] for item in result["embeddings"])
        chunks.extend(pdf_chunks)
        print(f"PDF {manifest['source_file']}: {len(pdf_chunks)} vectors", flush=True)
    store = MultimodalVectorStore()
    try:
        store.ensure_collection()
        count = store.upsert_chunks(chunks, vectors)
        store.flush()
        if count != len(chunks):
            raise RuntimeError("Incomplete vector upsert")
        print(f"Collection: {store.collection_name}; upserted: {count}; total: {store.count()}", flush=True)
    finally:
        store.close()


def main():
    parser = argparse.ArgumentParser(description="Build the unified multimodal knowledge index")
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--manifest", type=Path, help="MinerU chunks.json for the PDF")
    args = parser.parse_args()
    if bool(args.pdf) != bool(args.manifest):
        parser.error("--pdf and --manifest must be supplied together")
    if args.pdf:
        register_pdf(args.pdf, args.manifest)
    ingest()


if __name__ == "__main__":
    main()
