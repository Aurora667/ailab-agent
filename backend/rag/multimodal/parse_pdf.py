"""CLI: python -m rag.multimodal.parse_pdf <pdf> [--output <directory>]."""

import argparse
from pathlib import Path

from .mineru_parser import import_content, run_mineru
from .preview import write_preview


def main():
    command = argparse.ArgumentParser(description="Parse PDF with MinerU and inspect RAG chunks")
    command.add_argument("pdf", type=Path)
    command.add_argument("--output", type=Path)
    command.add_argument("--max-chars", type=int, default=1000)
    command.add_argument("--content-list", type=Path, help="Reuse an existing MinerU *_content_list.json")
    command.add_argument("--mineru", help="Path to the MinerU executable")
    command.add_argument("--device", default="cpu")
    command.add_argument("--language", default="en")
    command.add_argument("--model-source", default="modelscope", choices=["modelscope", "huggingface", "local"])
    command.add_argument("--embed", action="store_true", help="Call DashScope and write embeddings.json")
    args = command.parse_args()
    output = args.output or Path(__file__).resolve().parent / "output" / f"{args.pdf.stem}_mineru"
    content = args.content_list or run_mineru(args.pdf, output, args.mineru, args.device, args.language, args.model_source)
    manifest = import_content(args.pdf, content, output, args.max_chars)
    preview = write_preview(manifest, output)
    print("Pages:", len(manifest["pages"]))
    print("Chunks:", manifest["counts"])
    print("Preview:", preview.resolve())
    if args.embed:
        from .embeddings import embed_manifest
        result = embed_manifest(manifest, output)
        write_preview(manifest, output, result)
        print("Embeddings:", result["counts"])


if __name__ == "__main__":
    main()
