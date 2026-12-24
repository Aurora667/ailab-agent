"""AILab Workspace File API."""

import logging
import os
import secrets

from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    UploadFile,
)

from fastapi.responses import Response

from file_manager.storage import (
    WorkspaceFileStore,
    MAX_UPLOAD_BYTES,
    validate_scope_id,
)
from services.task_runs import TaskJournal

from file_manager.schemas import (
    WorkspaceTaskRequest,
)

from services.workspace_task_service import (
    WorkspaceTaskService,
    WorkspaceBusyError,
    build_generated_files_artifact,
)


logger = logging.getLogger(__name__)

LOCAL_USER_ID = "local-demo"


# ==================================================
# 1. 本地开发鉴权
# ==================================================

def require_workspace_token(
    token: str | None = Header(
        default=None,
        alias="X-Workspace-Token",
    ),
):

    expected = os.getenv(
        "AILAB_WORKSPACE_API_TOKEN"
    )

    if not expected:

        raise HTTPException(
            status_code=503,
            detail="Workspace API is not configured",
        )

    if not token or not secrets.compare_digest(
        token.encode("utf-8"),
        expected.encode("utf-8"),
    ):

        raise HTTPException(
            status_code=401,
            detail="Invalid workspace token",
        )


# ==================================================
# 2. 统一异常处理
# ==================================================

def call_service(function, *args, **kwargs):

    try:

        return function(*args, **kwargs)

    except WorkspaceBusyError:

        raise HTTPException(
            status_code=409,
            detail="Workspace is busy",
        )

    except FileNotFoundError:

        raise HTTPException(
            status_code=404,
            detail="File or task not found",
        )

    except ValueError:

        raise HTTPException(
            status_code=400,
            detail="Invalid workspace request or file",
        )

    except TimeoutError:

        raise HTTPException(
            status_code=504,
            detail="Workspace task timed out",
        )

    except Exception as exc:

        logger.error(
            "[Workspace API] Request failed: %s",
            type(exc).__name__,
        )

        raise HTTPException(
            status_code=502,
            detail="Workspace operation failed",
        )


# ==================================================
# 3. 真实文件下载响应
# ==================================================

def build_download_response(
    metadata,
    content,
):

    filename = quote(
        metadata["filename"],
        safe="",
    )

    return Response(

        content=content,

        media_type=metadata["media_type"],

        headers={
            "Content-Disposition": (
                'attachment; filename="download"; '
                f"filename*=UTF-8''{filename}"
            ),

            "X-Content-Type-Options": "nosniff",

            "Cache-Control": "private, no-store",
        },
    )


# ==================================================
# 4. Router
# ==================================================

def create_files_router(store=None):

    store = store or WorkspaceFileStore()

    service = WorkspaceTaskService(store)
    task_runs = TaskJournal(store.root / "task_runs.sqlite3")

    router = APIRouter(
        prefix="/workspace",
        tags=["workspace"],
        dependencies=[
            Depends(require_workspace_token)
        ],
    )

    @router.get("/threads/{thread_id}/executions")
    def list_executions(thread_id: str):
        return call_service(lambda: task_runs.list(validate_scope_id(thread_id)))

    @router.get("/threads/{thread_id}/execution-events")
    def list_execution_events(thread_id: str, after: int = 0):
        def page():
            thread = validate_scope_id(thread_id)
            return {"events": task_runs.list_events(thread, max(0, after)), "tasks": task_runs.list(thread, limit=-1)}
        return call_service(page)

    # --------------------------------------------------
    # 上传文件
    # --------------------------------------------------

    @router.post(
        "/threads/{thread_id}/uploads",
        status_code=201,
    )
    def upload_file(
        thread_id: str,
        file: UploadFile = File(...),
    ):

        # 只读取允许的最大容量 + 1 字节
        content = file.file.read(
            MAX_UPLOAD_BYTES + 1
        )

        if len(content) > MAX_UPLOAD_BYTES:

            raise HTTPException(
                status_code=413,
                detail="Upload exceeds size limit",
            )

        metadata = call_service(
            store.save_upload,
            LOCAL_USER_ID,
            thread_id,
            file.filename or "",
            content,
        )

        metadata["download_path"] = (
            f"/workspace/threads/{thread_id}"
            f"/uploads/{metadata['file_id']}"
            "/download"
        )

        return metadata

    # --------------------------------------------------
    # 下载原始上传文件
    # --------------------------------------------------

    @router.get(
        "/threads/{thread_id}/uploads/"
        "{file_id}/download"
    )
    def download_upload(
        thread_id: str,
        file_id: str,
    ):

        metadata, content = call_service(
            store.read_upload,
            LOCAL_USER_ID,
            thread_id,
            file_id,
        )

        return build_download_response(
            metadata,
            content,
        )

    # --------------------------------------------------
    # 执行 Workspace Agent
    # --------------------------------------------------

    @router.post(
        "/threads/{thread_id}/tasks",
        status_code=201,
    )
    def create_task(
        thread_id: str,
        request: WorkspaceTaskRequest,
    ):

        result = call_service(
            service.run,
            user_id=LOCAL_USER_ID,
            thread_id=thread_id,
            request=request,
        )

        return result.model_dump()

    # --------------------------------------------------
    # 获取历史产物信息
    # --------------------------------------------------

    @router.get(
        "/threads/{thread_id}/tasks/{task_id}"
    )
    def get_task(
        thread_id: str,
        task_id: str,
    ):

        manifest = call_service(
            store.get_manifest,
            LOCAL_USER_ID,
            thread_id,
            task_id,
        )

        # 仅返回可交付产物。
        # 不暴露完整内部快照和宿主机路径。
        artifact = (
            build_generated_files_artifact(
                manifest
            )
        )

        return artifact.model_dump()

    # --------------------------------------------------
    # 下载 Agent 生成文件
    # --------------------------------------------------

    @router.get(
        "/threads/{thread_id}/tasks/"
        "{task_id}/files/{file_id}/download"
    )
    def download_artifact(
        thread_id: str,
        task_id: str,
        file_id: str,
    ):

        metadata, content = call_service(
            store.read_artifact,
            LOCAL_USER_ID,
            thread_id,
            task_id,
            file_id,
        )

        return build_download_response(
            metadata,
            content,
        )

    return router


# ==================================================
# 5. 正式 Router + 独立测试 App
# ==================================================

router = create_files_router()

app = FastAPI(
    title="AILab Workspace API",
    version="1.0",
)

app.include_router(router)
