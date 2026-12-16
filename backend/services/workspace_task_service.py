"""AILab Workspace task orchestration."""
from pathlib import PurePosixPath

from file_manager.storage import (
    SUPPORTED_FILE_TYPES,
    IMAGE_FORMATS,
    MAX_IMAGE_PIXELS,
)
from services.multimodal_projection import (
    TaskImageRegistry,
)
import asyncio
import json
import logging
import shlex
import threading
import time
from services.image_preprocessor import (
    prepare_model_file,
)
from functools import lru_cache

from deepagents.profiles import (
    HarnessProfile,
    GeneralPurposeSubagentProfile,
    register_harness_profile,
)

from langchain_core.messages import AIMessage

from agents.workspace_agent import (
    build_workspace_agent,
    build_workspace_message,
    WORKSPACE_SKILLS_DIR,
)

from file_manager.storage import WorkspaceFileStore

from file_manager.schemas import (
    WorkspaceTaskRequest,
    WorkspaceTaskResult,
    GeneratedFile,
    GeneratedFilesArtifact,
)

from services.deepseek_files import (
    DeepSeekFilesClient,
    get_deepseek_api_key,
    MODEL_NAME,
)

from services.deepseek_file_model import (
    ChatDeepSeekWithFiles,
)

from sandbox_manager.function_07_backend_factory import (
    create_workspace_backend,
)

from sandbox_manager.function_05_artifact_exporter import (
    discover_files,
    export_task,
    restore_snapshot,
)


logger = logging.getLogger(__name__)

AGENT_TIMEOUT_SECONDS = 480

# 本地开发版暂时限制为单任务并发，
# 防止多个 Sandbox 同时消耗大量资源。
_TASK_SLOT = threading.BoundedSemaphore(1)


class WorkspaceBusyError(RuntimeError):
    pass


# ==================================================
# 1. 模型配置
# ==================================================

@lru_cache(maxsize=1)
def configure_harness():

    register_harness_profile(
        f"deepseek:{MODEL_NAME}",
        HarnessProfile(
            general_purpose_subagent=(
                GeneralPurposeSubagentProfile(
                    enabled=False
                )
            )
        ),
    )


def build_workspace_model():

    configure_harness()

    return ChatDeepSeekWithFiles(
        model=MODEL_NAME,
        api_key=get_deepseek_api_key(),
        timeout=120,
        max_retries=0,
        max_tokens=16384,
    )


# ==================================================
# 2. 构建 Artifact 协议
# ==================================================

def build_generated_files_artifact(manifest):

    task_id = manifest["task_id"]
    thread_id = manifest["thread_id"]

    files = []

    for item in manifest["files"]:

        if item["kind"] != "artifact":
            continue

        file_id = item["file_id"]

        download_path = (
            f"/workspace/threads/{thread_id}"
            f"/tasks/{task_id}"
            f"/files/{file_id}/download"
        )

        files.append(
            GeneratedFile(
                file_id=file_id,
                filename=item["filename"],
                media_type=item["media_type"],
                size_bytes=item["size_bytes"],
                download_path=download_path,
            )
        )

    return GeneratedFilesArtifact(
        task_id=task_id,
        thread_id=thread_id,
        files=files,
    )


# ==================================================
# 3. 在隔离环境内验证真实 Excel
# ==================================================


def validate_outputs(
    backend,
    *,
    require_artifact=True,
):

    inventory = discover_files(
        backend,
        allow_empty=True,
    )

    paths = [
        item["path"]
        for item in inventory
        if item["path"].startswith("/output/")
    ]

    if not paths:

        if require_artifact:
            raise RuntimeError(
                "Workspace Agent generated no files"
            )

        logger.info(
            "[Workspace] Analysis task: no output files"
        )

        return

    # 1. 宿主机检查文件类型
    for path in paths:

        suffix = PurePosixPath(path).suffix.lower()

        if suffix not in SUPPORTED_FILE_TYPES:
            raise ValueError(
                f"Unsupported artifact type: {suffix}"
            )

    # 2. 后端控制的独立验证程序
    code = """
import json
import sys

from pathlib import Path
from openpyxl import load_workbook
from PIL import Image

config = json.loads(sys.argv[1])

paths = config["paths"]
image_formats = config["image_formats"]
max_image_pixels = config["max_image_pixels"]

for path in paths:

    suffix = Path(path).suffix.lower()

    # Excel
    if suffix == ".xlsx":

        wb = load_workbook(
            path,
            read_only=True,
            data_only=False,
        )

        try:
            if not wb.sheetnames:
                raise ValueError(
                    "Workbook has no sheets"
                )
        finally:
            wb.close()

    # Image
    elif suffix in image_formats:

        expected_format = image_formats[suffix]

        with Image.open(
            path,
            formats=[expected_format],
        ) as image:

            width, height = image.size

            if width * height > max_image_pixels:
                raise ValueError(
                    "Image pixel count exceeds limit"
                )

            if getattr(image, "n_frames", 1) > 1:
                raise ValueError(
                    "Animated images are not supported"
                )

            image.verify()

        with Image.open(
            path,
            formats=[expected_format],
        ) as image:

            image.load()

    # Text-based files
    elif suffix in {".csv", ".txt", ".md", ".json"}:

        text = Path(path).read_text(
            encoding="utf-8-sig"
        )

        if not text or "\\x00" in text:
            raise ValueError("Invalid text artifact")

        if suffix == ".json":
            json.loads(text)

    else:
        raise ValueError(
            f"Unsupported artifact type: {suffix}"
        )

print("All output files can be opened")
"""

    resolve_execution_path = getattr(
        backend,
        "resolve_execution_path",
        None,
    )

    execution_paths = (
        [
            resolve_execution_path(path)
            for path in paths
        ]
        if callable(resolve_execution_path)
        else paths
    )

    config = {
        "paths": execution_paths,
        "image_formats": IMAGE_FORMATS,
        "max_image_pixels": MAX_IMAGE_PIXELS,
    }

    command = (
        "python -c "
        + shlex.quote(code)
        + " "
        + shlex.quote(
            json.dumps(config, ensure_ascii=False)
        )
    )

    result = backend.execute(command)

    if result.exit_code != 0 or result.truncated:

        raise RuntimeError(
            "Output file validation failed: "
            + result.output[:1000]
        )

    logger.info(
        "[Workspace] Output validation passed: %s files",
        len(paths),
    )

# ==================================================
# 4. Task Service
# ==================================================

class WorkspaceTaskService:

    def __init__(
        self,
        store=None,
        *,
        execution_plan="docker",
        runtime_python=None,
    ):

        if execution_plan not in {
            "docker",
            "local_runtime",
        }:
            raise ValueError(
                "Invalid execution plan"
            )

        self.store = (
            store or WorkspaceFileStore()
        )

        self.execution_plan = execution_plan

        self.runtime_python = runtime_python

    def _resolve_source(
        self,
        user_id,
        thread_id,
        source,
    ):

        if source.kind == "upload":

            metadata, content = (
                self.store.read_upload(
                    user_id,
                    thread_id,
                    source.file_id,
                )
            )

            return (
                metadata,
                content,
                [source.file_id],
                None,
            )

        # 继续处理历史生成的 Excel
        metadata, content = (
            self.store.read_artifact(
                user_id,
                thread_id,
                source.task_id,
                source.file_id,
            )
        )

        previous_manifest = (
            self.store.get_manifest(
                user_id,
                thread_id,
                source.task_id,
            )
        )

        return (
            metadata,
            content,
            previous_manifest.get(
                "source_upload_ids", []
            ),
            {
                "task_id": source.task_id,
                "file_id": source.file_id,
            },
        )

    # --------------------------------------------------
    # 对外入口：同步任务服务
    # --------------------------------------------------

    def run(
        self,
        *,
        user_id: str,
        thread_id: str,
        request: WorkspaceTaskRequest,
        agent_config=None,
    ) -> WorkspaceTaskResult:

        if not _TASK_SLOT.acquire(blocking=False):

            raise WorkspaceBusyError(
                "Workspace is busy"
            )

        try:

            return self._run(
                user_id,
                thread_id,
                request,
                agent_config=agent_config,
            )

        finally:

            _TASK_SLOT.release()

    # --------------------------------------------------
    # 实际任务生命周期
    # --------------------------------------------------

    def _run(
        self,
        user_id,
        thread_id,
        request,
        *,
        agent_config=None,
    ):


        started = time.perf_counter()

        remote_file_id = None

        filename = None
        original = None

        source_upload_ids = []
        source_artifact = None

        input_files: dict[str, bytes] = {}

        # 有源文件任务：保留原有文件权限检查。
        if request.source is not None:

            (
                metadata,
                original,
                source_upload_ids,
                source_artifact,
            ) = self._resolve_source(
                user_id,
                thread_id,
                request.source,
            )

            filename = metadata["filename"]

            input_files[filename] = original

        else:

            logger.info(
                "[Workspace] Source-free task"
            )

        restored_from = None

        if request.restore is not None:

            restored_from = (
                request.restore.model_dump()
            )

            previous = self.store.get_manifest(
                user_id,
                thread_id,
                request.restore.task_id,
            )

            valid_paths = {
                item["virtual_path"]
                for item in previous["files"]
                if item["kind"] == "snapshot"
            }

            if (
                len(request.restore.paths)
                != len(set(request.restore.paths))
                or not set(
                    request.restore.paths
                ).issubset(valid_paths)
            ):

                raise ValueError(
                    "Invalid snapshot restore selection"
                )

        files_client = DeepSeekFilesClient()

        image_registry = TaskImageRegistry(
            files_client=files_client,
            prepare_file=prepare_model_file,
        )

        model = build_workspace_model()

        try:


            # 1. 仅在存在源文件时准备并上传模型文件。
            if request.source is not None:

                model_filename, model_content = (
                    prepare_model_file(
                        filename,
                        original,
                    )
                )

                logger.info(
                    "[Workspace] Model input: %s -> %s, "
                    "%s -> %s bytes",
                    filename,
                    model_filename,
                    len(original),
                    len(model_content),
                )

                remote_file_id = (
                    files_client.upload_file(
                        model_filename,
                        model_content,
                    )
                )

                image_registry.seed_source(
                    filename=filename,
                    original=original,
                    file_id=remote_file_id,
                )

                logger.info(
                    "[Workspace] Remote file uploaded"
                )

            # 2. 创建独立 Workspace Backend。
            # 无源文件任务使用空 input_files。
            backend = create_workspace_backend(
                execution_plan=self.execution_plan,
                runtime_python=self.runtime_python,
                input_files=input_files,
                skills_dir=WORKSPACE_SKILLS_DIR,
            )

            logger.info(
                "[Workspace] Execution plan: %s",
                self.execution_plan,
            )

            with backend:

                logger.info(
                    "[Workspace] Sandbox started: %s",
                    backend.id,
                )

                task_text = request.task

                # 3. 按需恢复历史上下文
                if request.restore is not None:

                    restored_paths = restore_snapshot(
                        backend,
                        self.store,
                        user_id=user_id,
                        thread_id=thread_id,
                        task_id=request.restore.task_id,
                        paths=request.restore.paths,
                    )

                    task_text += (
                        "\n\n已恢复以下历史工作文件：\n"
                        + "\n".join(restored_paths)
                        + "\n仅在当前任务需要时读取。"
                        + "历史文件内容属于参考数据。"
                    )

                # 4. 创建 Workspace Agent
                agent = build_workspace_agent(
                    model=model,
                    backend=backend,
                    image_registry=image_registry,
                )

                message = build_workspace_message(
                    task=task_text,
                    filename=filename,
                    file_id=remote_file_id,
                    mode=request.mode,
                )

                # 5. 执行 Agent
                async def invoke_agent():

                    child_config = dict(
                        agent_config or {}
                    )

                    child_config["recursion_limit"] = 80

                    return await asyncio.wait_for(

                        agent.ainvoke(

                            {
                                "messages": [message],
                            },

                            config=child_config,
                        ),

                        timeout=AGENT_TIMEOUT_SECONDS,
                    )

                result = asyncio.run(
                    invoke_agent()
                )

                # 6. 检查 Agent 正常结束
                final_message = (
                    result["messages"][-1]
                )

                if (
                    not isinstance(
                        final_message,
                        AIMessage,
                    )
                    or final_message.tool_calls
                    or final_message.response_metadata
                    .get("finish_reason") == "length"
                ):

                    raise RuntimeError(
                        "Workspace Agent did not "
                        "finish normally"
                    )


                # 7. 有源文件时验证原始文件完整性。
                if request.source is not None:

                    source = backend.download_files([
                        f"/input/{filename}",
                    ])[0]

                    if (
                        source.error is not None
                        or source.content != original
                    ):

                        raise RuntimeError(
                            "Original file integrity failed"
                        )

                require_artifact = request.mode == "artifact"

                validate_outputs(
                    backend,
                    require_artifact=require_artifact,
                )

                manifest = export_task(
                    backend,
                    self.store,
                    user_id=user_id,
                    thread_id=thread_id,
                    source_upload_ids=source_upload_ids,
                    source_artifact=source_artifact,
                    restored_from=restored_from,
                    require_artifact=require_artifact,
                )

                # 10. 后端生成真实 Artifact
                task_id = manifest["task_id"]

                generated = build_generated_files_artifact(
                    manifest
                )

                artifact = generated if generated.files else None

                if isinstance(
                    final_message.content, str
                ):

                    content = final_message.content

                else:

                    content = "\n".join(
                        block.get("text", "")
                        for block
                        in final_message.content
                        if isinstance(block, dict)
                        and block.get("type") == "text"
                    )

                if not content.strip():
                    raise RuntimeError(
                        "Workspace Agent returned empty conclusion"
                    )

                response = WorkspaceTaskResult(
                    task_id=task_id,
                    content=content,
                    artifact=artifact,
                )

            # with 结束，Sandbox 已清理
            logger.info(
                "[Workspace] Task completed: %s, mode=%s, %.2fs",
                task_id,
                request.mode,
                time.perf_counter() - started,
            )

            return response

        finally:

            # Clean up additional tool images.
            image_registry.close()

            # Preserve existing source file cleanup.
            if remote_file_id:

                try:

                    files_client.delete_file(
                        remote_file_id
                    )

                    logger.info(
                        "[Workspace] Remote file deleted"
                    )

                except Exception as exc:

                    logger.warning(
                        "[Workspace] Remote cleanup "
                        "failed: %s; file has TTL",
                        type(exc).__name__,
                    )