"""
AILab RAG - 知识库文件下载接口。

功能：
1. 根据 doc_id 定位原始 Markdown 文件
2. 校验文档是否允许下载
3. 校验文件路径和文件状态
4. 通过 HTTP 返回原始文件

不访问 Milvus，不调用 Embedding API。
"""

from pathlib import Path
import json
import re
from api.mcp_api import router as mcp_router
from fastapi import FastAPI, APIRouter, HTTPException
from fastapi.responses import FileResponse
from api.skills_api import router as skills_router
from rag.text.config import DOCUMENTS_DIR
from rag.multimodal.config import PDF_DOCUMENTS_DIR
from api.files_api import router as workspace_router

# --------------------------------------------------
# 1. 创建路由
# --------------------------------------------------

router = APIRouter(
    prefix="/knowledge",
    tags=["Knowledge Base"],
)


# --------------------------------------------------
# 2. 文档注册表
# --------------------------------------------------

DOCUMENT_REGISTRY: dict[str, str] = {
    "ML-001": "ML-001_modeling_standard.md",

    "ML-002": "ML-002_model_selection_guide.md",

    "DATA-001": "DATA-001_dataset_standard.md",

    "INFRA-001": "INFRA-001_gpu_resource_policy.md",

    "OPS-001": "OPS-001_training_operations.md",
}


# --------------------------------------------------
# 3. 根据 doc_id 定位原始文件
# --------------------------------------------------

def resolve_document_path(doc_id: str) -> Path:
    """安全地定位已登记的原始 Markdown 文件。"""
    if re.fullmatch(r"pdf-[0-9a-f]{12}", doc_id):
        folder, manifest = resolve_pdf_document(doc_id)
        file_path = (folder / manifest["source_file"]).resolve()
        if file_path.parent != folder or file_path.suffix.lower() != ".pdf" or not file_path.is_file():
            raise HTTPException(status_code=404, detail="PDF source not found.")
        return file_path

    file_name = DOCUMENT_REGISTRY.get(doc_id)

    # 不允许访问未登记的文档
    if file_name is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found.",
        )

    # 原始文档目录
    root_dir = DOCUMENTS_DIR.resolve()

    # 构造实际文件路径
    file_path = (root_dir / file_name).resolve()

    # 防止访问知识库目录之外的文件
    if file_path.parent != root_dir:
        raise HTTPException(
            status_code=403,
            detail="Invalid document path.",
        )

    # 检查文件是否存在
    if not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Source file not found.",
        )

    # 目前只允许下载 Markdown
    if file_path.suffix.lower() != ".md":
        raise HTTPException(
            status_code=403,
            detail="Unsupported file type.",
        )

    return file_path


def resolve_pdf_document(doc_id: str) -> tuple[Path, dict]:
    if not re.fullmatch(r"pdf-[0-9a-f]{12}", doc_id):
        raise HTTPException(status_code=404, detail="PDF not found.")
    root = PDF_DOCUMENTS_DIR.resolve()
    folder = (root / doc_id).resolve()
    manifest_path = folder / "chunks.json"
    if folder.parent != root or not manifest_path.is_file():
        raise HTTPException(status_code=404, detail="PDF not found.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("doc_id") != doc_id:
        raise HTTPException(status_code=404, detail="PDF not found.")
    return folder, manifest


# --------------------------------------------------
# 4. 原始文档下载接口
# --------------------------------------------------

@router.get("/documents/{doc_id}/download")
def download_document(doc_id: str):

    # 获取原始文件
    file_path = resolve_document_path(doc_id)

    # 返回文件附件
    return FileResponse(
        path=file_path,
        filename=file_path.name,
        media_type="application/pdf" if file_path.suffix.lower() == ".pdf" else "text/markdown",
        headers={
            "Cache-Control": "no-store",
        },
    )


@router.get("/documents/{doc_id}/assets/{asset_name}")
def get_document_asset(doc_id: str, asset_name: str):
    folder, manifest = resolve_pdf_document(doc_id)
    registered = {Path(chunk["asset"]).name for chunk in manifest["chunks"] if chunk.get("asset")}
    if asset_name not in registered:
        raise HTTPException(status_code=404, detail="Knowledge asset not found.")
    root = (folder / "assets").resolve()
    path = (root / asset_name).resolve()
    if path.parent != root or path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"} or not path.is_file():
        raise HTTPException(status_code=404, detail="Knowledge asset not found.")
    return FileResponse(path, headers={"Cache-Control": "public, max-age=3600"})


# --------------------------------------------------
# 5. 创建自定义 FastAPI 应用
# --------------------------------------------------

app = FastAPI(
    title="AILab Knowledge API",
    version="1.0.0",
)

app.include_router(router)
app.include_router(skills_router)
app.include_router(mcp_router)
app.include_router(workspace_router)
