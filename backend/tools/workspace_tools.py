"""Workspace Agent-as-Tool bridge."""

import asyncio
import contextvars
import json
import logging
import os
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from langchain.tools import ToolRuntime, tool
from langchain_core.tools import ToolException

from file_manager.storage import validate_scope_id

from file_manager.schemas import (
    FileReference,
    SnapshotReference,
    WorkspaceTaskRequest,
)

from services.workspace_task_service import (
    WorkspaceTaskService,
    WorkspaceBusyError,
)
from services.task_runs import get_active_task

from ptc.artifact_bridge import (
    require_artifact_scope,
    publish_artifact,
    iter_available_artifacts,
)


logger = logging.getLogger(__name__)

LOCAL_USER_ID = "local-demo"

workspace_service = WorkspaceTaskService()


# ==================================================
# 1. 模型可见的简化文件引用
# ==================================================

class WorkspaceToolSource(BaseModel):

    # 兼容历史消息中可能包含的 task_id。
    # 但不再使用模型提供的 task_id。
    model_config = ConfigDict(
        extra="ignore"
    )

    kind: Literal["upload", "artifact"]

    file_id: str = Field(
        pattern=r"^[0-9a-f]{32}$"
    )


# ==================================================
# 2. 从真实 Artifact 中解析文件引用
# ==================================================

def resolve_workspace_source(
    source: WorkspaceToolSource,
    runtime: ToolRuntime,
    thread_id: str,
) -> FileReference:

    # 原始上传文件不需要 task_id。
    if source.kind == "upload":

        return FileReference(
            kind="upload",
            file_id=source.file_id,
        )

    matched_task_ids = set()

    # 同时支持：
    # 1. Native 历史 Artifact
    # 2. PTC 历史 Artifact
    # 3. 当前 run_code 中刚生成的 Artifact
    artifacts = list(
        iter_available_artifacts(
            runtime,
            "run_workspace_agent",
        )
    )

    logger.info(
        "[Workspace Reference] available artifacts=%d",
        len(artifacts),
    )

    for artifact in artifacts:

        # 严格限制在当前会话。
        if artifact.get("thread_id") != thread_id:
            continue

        task_id = artifact.get("task_id")

        if not isinstance(task_id, str):
            continue

        files = artifact.get("files", [])

        if not isinstance(files, list):
            continue

        for item in files:

            if not isinstance(item, dict):
                continue

            if item.get("file_id") == source.file_id:

                matched_task_ids.add(task_id)

    # 不允许猜测 task_id，
    # 不允许自动回退到原始上传文件。
    if not matched_task_ids:

        raise ToolException(
            "当前会话中找不到指定的生成文件。"
            "请检查真实文件引用，"
            "不要使用原始上传文件替代该历史产物。"
        )

    # 正常情况下，同一个 file_id
    # 只能对应一个 task_id。
    if len(matched_task_ids) != 1:

        raise ToolException(
            "历史文件引用存在冲突，"
            "无法安全确定文件来源。"
        )

    task_id = next(
        iter(matched_task_ids)
    )

    reference = FileReference(
        kind="artifact",
        task_id=task_id,
        file_id=source.file_id,
    )

    logger.info(
        "[Workspace Reference] "
        "resolved artifact file_id=%s -> task_id=%s",
        reference.file_id,
        reference.task_id,
    )

    return reference


# ==================================================
# 3. 获取真实会话 ID
# ==================================================

def get_workspace_thread_id(
    runtime: ToolRuntime,
):

    # 优先使用框架原生执行信息。
    execution_info = getattr(
        runtime,
        "execution_info",
        None,
    )

    thread_id = getattr(
        execution_info,
        "thread_id",
        None,
    )

    # 兼容 RunnableConfig。
    if not thread_id:

        thread_id = (
            runtime.config
            .get("configurable", {})
            .get("thread_id")
        )

    if not thread_id:

        raise ToolException(
            "当前任务缺少有效的会话 ID，"
            "无法访问 Workspace 文件。"
        )

    thread_id = str(thread_id)

    return validate_scope_id(thread_id)


# ==================================================
# 4. 子 Agent 回调配置
# ==================================================

def build_child_config(
    runtime: ToolRuntime,
):

    config = {}

    callbacks = runtime.config.get(
        "callbacks"
    )

    if callbacks is not None:

        config["callbacks"] = callbacks

    config["tags"] = [

        *runtime.config.get("tags", []),

        "workspace-agent",
    ]

    return config


# ==================================================
# 5. 获取用户选择的 Workspace 执行环境
# ==================================================

def resolve_workspace_execution_plan(
    runtime: ToolRuntime,
) -> str:

    configurable = (
        runtime.config.get("configurable") or {}
    )

    execution_plan = configurable.get(
        "workspace_execution_plan",
        "docker",
    )

    if execution_plan not in (
        "docker",
        "local_runtime",
    ):

        raise ToolException(
            "不支持的 Workspace 执行环境。"
        )

    if execution_plan == "local_runtime":

        if os.environ.get(
            "AILAB_ENABLE_LOCAL_RUNTIME"
        ) != "1":

            raise ToolException(
                "当前服务未启用 Local Runtime。"
            )

        if os.name != "nt":

            raise ToolException(
                "当前 Local Runtime 仅支持 Windows。"
            )

        runtime_python = os.environ.get(
            "AILAB_RUNTIME_PYTHON"
        )

        if (
            not runtime_python
            or not os.path.isfile(runtime_python)
        ):

            raise ToolException(
                "Local Runtime Python 解释器未正确配置。"
            )

    return execution_plan


# ==================================================
# 6. Workspace Agent Tool
# ==================================================

async def _run_workspace_agent(
    task: str,
    runtime: ToolRuntime,
    source: WorkspaceToolSource | None = None,
    restore: SnapshotReference | None = None,
    mode: Literal["analysis", "artifact"] = "artifact",
    *,
    provider: str = "deepseek",
):

    """委派 Workspace Agent 完成真实文件处理和计算任务。

    支持 Excel、CSV、TXT、Markdown、JSON 和静态图片。

    适用于文件理解、数据分析、图片分析、文件修改、
    清洗、统计、绘图、格式转换及从零生成真实文件。

    Args:
        task:
            忠实描述用户需要完成的任务，
            包含必要的数据、约束和交付要求。
        source:
            可选的真实源文件引用。
            原始上传文件使用 kind=upload。
            历史生成文件使用 kind=artifact。
            只需要 kind 和 file_id。
            历史产物所属 task_id 由后端自动解析。
            不依赖已有文件的任务可以省略 source。
            需要处理已有文件时必须提供真实文件引用，
            不得编造文件 ID。
        restore:
            可选的历史任务内部文件恢复信息。
            仅在确实需要历史代码或工具结果时使用。
        mode:
            analysis：只需要理解、分析、计算或文字回答，
            不强制生成文件。
            artifact：用户需要修改、生成、转换或下载文件，
            必须生成真实交付产物。
    """

    try:

        # PTC 调用必须具备有效的 Artifact Scope。
        # Native 调用保持原有逻辑。
        require_artifact_scope(
            runtime,
            "run_workspace_agent",
        )

        # 获取真实会话 ID。
        thread_id = get_workspace_thread_id(
            runtime
        )

        # 获取前端选择的执行环境。
        execution_plan = resolve_workspace_execution_plan(
            runtime
        )

        # 默认复用原有 Docker Service。
        # Local Runtime 使用独立 Service。
        # 两种执行环境共享同一个 File Store。
        if execution_plan == "docker":

            service = workspace_service

        else:

            service = WorkspaceTaskService(
                store=workspace_service.store,
                execution_plan=execution_plan,
            )

        # 统一解析上传文件或历史生成文件。
        # 支持 Native 和 PTC Artifact。
        resolved_source = None

        if source is not None:

            resolved_source = resolve_workspace_source(
                source=source,
                runtime=runtime,
                thread_id=thread_id,
            )

        request = WorkspaceTaskRequest(
            task=task,
            source=resolved_source,
            restore=restore,
            mode=mode,
        )

        child_config = build_child_config(
            runtime
        )

        logger.info(
            "[Workspace Bridge] thread=%s, source=%s, "
            "mode=%s, execution_plan=%s",
            thread_id,
            (
                request.source.kind
                if request.source is not None
                else "none"
            ),
            request.mode,
            execution_plan,
        )

        # 在独立线程中运行同步 Task Service。
        # 不直接继承父 Graph 的运行时 Context，
        # 只显式传递需要的 tracing callbacks。
        isolated_context = contextvars.Context()

        task_execution = get_active_task("run_workspace_agent")
        graph_checkpointer = (runtime.config.get("configurable") or {}).get("__pregel_checkpointer")
        graph_loop = asyncio.get_running_loop() if task_execution is not None and graph_checkpointer is not None else None

        worker = asyncio.create_task(asyncio.to_thread(
            isolated_context.run,
            service.run,
            user_id=LOCAL_USER_ID,
            thread_id=thread_id,
            request=request,
            agent_config=child_config,
            provider=provider,
            task_execution=task_execution,
            graph_checkpointer=graph_checkpointer if task_execution is not None else None,
            graph_loop=graph_loop,
        ))
        try:
            result = await asyncio.shield(worker)
        except asyncio.CancelledError:
            # Blocking Sandbox workers do not stop when their wrapper is cancelled.
            # Keep the task lease until the worker exits.
            await asyncio.gather(worker, return_exceptions=True)
            raise

        # 获取真实 Workspace Artifact。
        artifact = (
            result.artifact.model_dump(mode="json")
            if result.artifact is not None
            else None
        )

        # 如果当前是 PTC 调用，
        # 将真实 Artifact 登记到本次 run_code 的收集器。
        #
        # Native 调用时不进行额外收集，
        # 仍由原生 ToolMessage 保存 Artifact。
        publish_artifact(
            runtime=runtime,
            tool_name="run_workspace_agent",
            artifact=artifact,
        )

        files = artifact["files"] if artifact else []

        # 模型可见的精简业务结果。
        # 不包含文件二进制、图片 Base64 等数据。
        content = {
            "agent": "workspace-agent",
            "status": "success",
            "mode": request.mode,
            "conclusion": result.content,
            "task_id": result.task_id,
            "files": [
                {
                    "kind": "artifact",
                    "file_id": item["file_id"],
                    "filename": item["filename"],
                    "size_bytes": item["size_bytes"],
                }
                for item in files
            ],
        }

        logger.info(
            "[Workspace Bridge] completed: %s, "
            "mode=%s, execution_plan=%s",
            result.task_id,
            request.mode,
            execution_plan,
        )

        # 保留原生 content_and_artifact 返回协议。
        return (
            json.dumps(
                content,
                ensure_ascii=False,
            ),
            artifact,
        )

    except ToolException:

        raise

    except WorkspaceBusyError as exc:

        raise ToolException(
            "Workspace 当前正在执行其他任务，"
            "请告知用户稍后重新尝试。"
        ) from exc

    except FileNotFoundError as exc:

        raise ToolException(
            "当前会话中不存在指定文件或历史任务，"
            "请检查文件引用。"
        ) from exc

    except ValueError as exc:

        raise ToolException(
            "文件引用或 Workspace 任务参数不合法。"
        ) from exc

    except TimeoutError as exc:

        raise ToolException(
            "Workspace 任务执行超时，"
            "本次未返回新的交付文件。"
        ) from exc

    except Exception as exc:

        logger.exception(
            "[Workspace Bridge] task failed"
        )

        raise ToolException(
            "Workspace 文件处理失败，"
            "本次未返回新的交付文件。"
        ) from exc


# ==================================================
# Workspace Provider-bound Tool Factory
# ==================================================

def build_workspace_agent_tool(
    provider: str = "deepseek",
):

    if provider not in {
        "deepseek",
        "vllm",
    }:

        raise ValueError(
            f"Unsupported Workspace provider: {provider}"
        )

    async def run_workspace_agent(
        task: str,
        runtime: ToolRuntime,
        source: WorkspaceToolSource | None = None,
        restore: SnapshotReference | None = None,
        mode: Literal["analysis", "artifact"] = "artifact",
    ):

        return await _run_workspace_agent(
            task=task,
            runtime=runtime,
            source=source,
            restore=restore,
            mode=mode,
            provider=provider,
        )

    run_workspace_agent.__doc__ = (
        _run_workspace_agent.__doc__
    )

    workspace_tool = tool(
        "run_workspace_agent",
        response_format="content_and_artifact",
    )(run_workspace_agent)

    workspace_tool.handle_tool_error = True

    return workspace_tool


# Backward compatibility.
run_workspace_agent = build_workspace_agent_tool(
    provider="deepseek"
)
