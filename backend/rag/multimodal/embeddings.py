"""Generate all knowledge vectors in one DashScope multimodal space."""

import base64
import json
import mimetypes
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from .config import (DASHSCOPE_API_KEY, MULTIMODAL_EMBEDDING_DIMENSION,
                     MULTIMODAL_EMBEDDING_MODEL, MULTIMODAL_EMBEDDING_URL)


class MultimodalEmbedding:
    def __init__(self):
        if not DASHSCOPE_API_KEY:
            raise ValueError("Missing DASHSCOPE_API_KEY")
        self.model = MULTIMODAL_EMBEDDING_MODEL
        self.dimension = MULTIMODAL_EMBEDDING_DIMENSION
        self.client = httpx.Client(timeout=120.0, headers={"Authorization": f"Bearer {DASHSCOPE_API_KEY}"})

    def embed(self, text: str = "", image: Path | None = None) -> list[float]:
        contents = []
        if text.strip():
            contents.append({"text": text})
        if image is not None:
            data = image.read_bytes()
            mime = mimetypes.guess_type(image.name)[0]
            if mime not in ("image/png", "image/jpeg", "image/bmp", "image/webp"):
                raise ValueError(f"Unsupported image format: {image.suffix}")
            if len(data) > 10 * 1024 * 1024:
                raise ValueError(f"Image exceeds 10 MiB: {image.name}")
            encoded = base64.b64encode(data).decode("ascii")
            contents.append({"image": f"data:{mime};base64,{encoded}"})
        if not contents:
            raise ValueError("Empty multimodal embedding input")
        response = self.client.post(MULTIMODAL_EMBEDDING_URL, json={
            "model": self.model, "input": {"contents": contents},
            "parameters": {"enable_fusion": True, "dimension": self.dimension},
        })
        response.raise_for_status()
        result = response.json().get("output", {}).get("embeddings", [])
        if len(result) != 1 or len(result[0].get("embedding", [])) != self.dimension:
            raise RuntimeError("Unexpected DashScope fused embedding response")
        return result[0]["embedding"]

    def close(self):
        self.client.close()

    def embed_query(self, text: str) -> list[float]:
        return self.embed(text)

    def embed_many(self, inputs: list[tuple[str, Path | None]], workers: int = 4):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(lambda item: self.embed(*item), inputs))


def embed_manifest(manifest: dict, output: Path) -> dict:
    """Persist one vector per chunk, including text-only inputs."""
    chunks = manifest["chunks"]
    inputs = []
    for chunk in chunks:
        asset = (output / chunk["asset"]).resolve() if chunk.get("asset") else None
        if asset and not asset.is_relative_to(output.resolve()):
            raise ValueError("Invalid chunk asset path")
        text = "\n\n".join(dict.fromkeys(filter(None, [manifest["title"], chunk.get("section"), chunk["text"]])))
        inputs.append((text, asset))
    client = MultimodalEmbedding()
    try:
        vectors = client.embed_many(inputs)
    finally:
        client.close()
    image_count = sum(image is not None for _, image in inputs)
    result = {"doc_id": manifest["doc_id"], "parser": manifest["parser"],
              "counts": {"text": len(chunks) - image_count, "image_text": image_count},
              "embeddings": [{"chunk_id": c["chunk_id"], "model": client.model, "space": "multimodal", "dimension": len(v), "vector": v} for c, v in zip(chunks, vectors, strict=True)]}
    tmp = output / "embeddings.json.tmp"
    tmp.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    tmp.replace(output / "embeddings.json")
    return result
