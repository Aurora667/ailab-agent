"""AILab Workspace task orchestration."""
from pathlib import PurePosixPath
from settings import (
    create_model,
    get_model_profile_key,
)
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
from services.vllm_image_registry import (
    VLLMTaskImageRegistry,
)
from services.workspace_checkpoint import (
    capture_workspace_files,
    find_workspace_checkpoint,
    last_tool_result,
    refresh_workspace_messages,
    restore_workspace_checkpoint,
    restore_workspace_files,
)
from services.task_lifecycle import _flush_local_graph_state

from services.multimodal_projection import (
    SUFFIX_MIME,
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

# ==================================================
# 1. 模型配置
# ==================================================

@lru_cache(maxsize=4)
def configure_harness(
    profile_key: str = f"deepseek:{MODEL_NAME}",
):

    register_harness_profile(
        profile_key,
        HarnessProfile(
            general_purpose_subagent=(
                GeneralPurposeSubagentProfile(
                    enabled=False
                )
            )
        ),
    )


def build_workspace_model(
    provider: str = "deepseek",
):

    if provider == "deepseek":

        model = ChatDeepSeekWithFiles(
            model=MODEL_NAME,
            api_key=get_deepseek_api_key(),
            timeout=120,
            max_retries=0,
            max_tokens=16384,
        )

    elif provider == "vllm":

        model = create_model(
            provider="vllm"
        )

    else:

        raise ValueError(
            f"Unsupported Workspace model provider: {provider}"
        )

    profile_key = get_model_profile_key(
        model
    )

    configure_harness(
        profile_key
    )

    logger.info(
        "[Workspace] Model provider=%s, model=%s, profile=%s",
        provider,
        model.model_name,
        profile_key,
    )

    return model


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
        provider: str = "deepseek",
        task_execution=None,
        graph_checkpointer=None,
        graph_loop=None,
    ) -> WorkspaceTaskResult:

        if task_execution is not None:
            # A committed manifest survives a crash before the parent's ToolMessage.
            try:
                manifest = self.store.get_manifest(user_id, thread_id, task_execution.task_id)
            except FileNotFoundError:
                manifest = None
            if manifest is not None and manifest.get("conclusion"):
                generated = build_generated_files_artifact(manifest)
                return WorkspaceTaskResult(
                    task_id=manifest["task_id"], content=manifest["conclusion"],
                    artifact=generated if generated.files else None,
                )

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
                provider=provider,
                task_execution=task_execution,
                graph_checkpointer=graph_checkpointer,
                graph_loop=graph_loop,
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
        provider: str = "deepseek",
        task_execution=None,
        graph_checkpointer=None,
        graph_loop=None,
    ):


        started = time.perf_counter()
        native_graph = task_execution is not None and graph_checkpointer is not None
        if task_execution is not None:
            task_execution.phase("preparing_workspace")

        def run_child(coroutine):
            # A production async saver belongs to the parent's event loop.
            # The blocking Workspace service stays in its isolated worker.
            if graph_loop is not None:
                return asyncio.run_coroutine_threadsafe(coroutine, graph_loop).result()
            return asyncio.run(coroutine)

        remote_file_id = None
        image_attachment = None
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

        # ==============================================
        # Provider-specific model and image registry
        # ==============================================

        files_client = None

        if provider == "deepseek":

            files_client = DeepSeekFilesClient()

            image_registry = TaskImageRegistry(
                files_client=files_client,
                prepare_file=prepare_model_file,
            )

        elif provider == "vllm":

            image_registry = VLLMTaskImageRegistry(
                prepare_file=prepare_model_file,
                max_images=2,
            )

        else:

            raise ValueError(
                f"Unsupported Workspace provider: {provider}"
            )

        model = build_workspace_model(
            provider=provider
        )

        try:


            # ==============================================
            # Prepare source file for the selected provider
            # ==============================================

            if request.source is not None:

                if provider == "deepseek":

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

                    remote_file_id = files_client.upload_file(
                        model_filename,
                        model_content,
                    )

                    image_registry.seed_source(
                        filename=filename,
                        original=original,
                        file_id=remote_file_id,
                    )

                    logger.info(
                        "[Workspace] Remote file uploaded"
                    )

                elif provider == "vllm":

                    suffix = PurePosixPath(
                        filename
                    ).suffix.lower()

                    if suffix in SUFFIX_MIME:

                        image_attachment = (
                            image_registry.register_attachment(
                                filename=filename,
                                original=original,
                            )
                        )

                        logger.info(
                            "[Workspace] Local image registered: %s",
                            filename,
                        )

                    else:

                        logger.info(
                            "[Workspace] Local source file: %s",
                            filename,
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
                checkpoint = task_execution.load_checkpoint() if task_execution is not None else None
                recovered_messages = {} if native_graph else None
                child_config = dict(agent_config or {})
                child_config["recursion_limit"] = 80
                execution_trace = None
                if task_execution is not None:
                    from services.execution_trace import ExecutionTrace, attach_trace

                    execution_trace = ExecutionTrace(task_execution, backend)
                    attach_trace(child_config, execution_trace)
                native_checkpoint = None
                if native_graph:
                    child_config["configurable"] = {"thread_id": task_execution.bind_workspace_graph()}

                agent = build_workspace_agent(
                    model=model,
                    backend=backend,
                    image_registry=image_registry,
                    task_execution=task_execution,
                    graph_checkpointer=graph_checkpointer if native_graph else None,
                    recovery_messages=recovered_messages,
                    execution_trace=execution_trace,
                )
                if native_graph:
                    native_checkpoint = run_child(find_workspace_checkpoint(agent, child_config, task_execution))

                # 3. 按需恢复历史上下文
                if request.restore is not None:
                    if checkpoint is None and native_checkpoint is None:
                        restored_paths = restore_snapshot(
                            backend,
                            self.store,
                            user_id=user_id,
                            thread_id=thread_id,
                            task_id=request.restore.task_id,
                            paths=request.restore.paths,
                        )
                    else:
                        restored_paths = list(request.restore.paths)

                    task_text += (
                        "\n\n已恢复以下历史工作文件：\n"
                        + "\n".join(restored_paths)
                        + "\n仅在当前任务需要时读取。"
                        + "历史文件内容属于参考数据。"
                    )

                message = build_workspace_message(
                    task=task_text,
                    filename=filename,
                    file_id=remote_file_id,
                    mode=request.mode,
                    provider=provider,
                    image_attachment=image_attachment,
                )

                graph_input = None
                completed_state = None
                if native_checkpoint is not None:
                    task_execution.phase("restoring_checkpoint")
                    state, files = native_checkpoint
                    restore_workspace_files(backend, files)
                    saved_messages = state.values["messages"]
                    refreshed = refresh_workspace_messages(saved_messages, message)
                    recovered_messages.update({
                        old.id: new for old, new in zip(saved_messages, refreshed, strict=True)
                        if old.id and old is not new
                    })
                    child_config["configurable"] = state.config["configurable"]
                    if not state.next:
                        completed_state = state.values
                    logger.info(
                        "[Workspace] Resuming native checkpoint %s, next=%s, files=%s",
                        state.config["configurable"]["checkpoint_id"], state.next, len(files),
                    )
                else:
                    messages = [message]
                    if checkpoint is not None:
                        task_execution.phase("restoring_checkpoint")
                        messages = restore_workspace_checkpoint(backend, checkpoint, message)
                    graph_input = {"messages": messages}
                    if native_graph:
                        # An old task migrates from its complete legacy snapshot.
                        graph_input["workspace_snapshot_id"] = task_execution.save_workspace_snapshot(
                            capture_workspace_files(backend), initial=True,
                        )
                        graph_input["workspace_snapshot_tool"] = last_tool_result(messages)
                if task_execution is not None:
                    task_execution.phase("executing_workspace")

                # 5. 执行 Agent
                async def invoke_agent():
                    return await asyncio.wait_for(
                        agent.ainvoke(
                            graph_input,
                            config=child_config,
                            **({"durability": "sync"} if native_graph else {}),
                        ),
                        timeout=AGENT_TIMEOUT_SECONDS,
                    )

                result = completed_state if completed_state is not None else run_child(invoke_agent())
                if native_graph:
                    _flush_local_graph_state()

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

                content = final_message.content if isinstance(final_message.content, str) else "\n".join(
                    block.get("text", "") for block in final_message.content
                    if isinstance(block, dict) and block.get("type") == "text"
                )
                if not content.strip():
                    raise RuntimeError("Workspace Agent returned empty conclusion")

                if execution_trace is not None:
                    from services.execution_trace import consecutive_failures

                    if consecutive_failures(result["messages"]):
                        raise RuntimeError("Workspace Agent finished with an unresolved Python execution failure")

                if task_execution is not None:
                    task_execution.phase("exporting_workspace")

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
                    task_id=task_execution.task_id if task_execution else None,
                    conclusion=content if task_execution else None,
                )

                # 10. 后端生成真实 Artifact
                task_id = manifest["task_id"]

                generated = build_generated_files_artifact(
                    manifest
                )

                artifact = generated if generated.files else None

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
            if (
                remote_file_id
                and files_client is not None
            ):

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
