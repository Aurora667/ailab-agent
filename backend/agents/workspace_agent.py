"""AILab Workspace Agent.

使用 DeepAgents 原生 Sandbox Tools，
处理用户文件并生成真实产物。
"""
from services.multimodal_projection import (
    MultimodalProjectionMiddleware,
)
from pathlib import Path
from ptc.tool_visibility import (
    WorkspacePTCVisibilityMiddleware,
)
from deepagents import create_deep_agent

from langchain_core.messages import HumanMessage
from ptc.middleware import (
    build_workspace_ptc_middleware,
)
from ptc.registry import get_workspace_ptc_tool_names
from ptc.workspace_text import build_read_text_file
from sandbox_manager.function_04_context import (
    build_workspace_context_middleware,
)
from services.multimodal_projection import (
    ATTACHMENT_KEY,
)

BACKEND_DIR = Path(
    __file__
).resolve().parents[1]

PROJECT_DIR = BACKEND_DIR.parent

WORKSPACE_SKILLS_DIR = (
    PROJECT_DIR / "workspace_skills"
)

WORKSPACE_PROMPT_PATH = (
    BACKEND_DIR
    / "prompts"
    / "workspace.md"
)

LOCAL_RUNTIME_PROMPT_PATH = (
    BACKEND_DIR
    / "prompts"
    / "workspace_local_runtime.md"
)

def build_workspace_system_prompt(backend):

    prompt = WORKSPACE_PROMPT_PATH.read_text(
        encoding="utf-8-sig"
    )

    execution_plan = getattr(
        backend,
        "execution_plan",
        "docker",
    )

    start_marker = "<!-- DOCKER_RUNTIME_START -->"
    end_marker = "<!-- DOCKER_RUNTIME_END -->"

    # Plan A: Docker Sandbox
    if execution_plan == "docker":

        return (
            prompt
            .replace(start_marker, "")
            .replace(end_marker, "")
        )

    # Reject unknown execution plans.
    if execution_plan != "local_runtime":

        raise ValueError(
            f"Unsupported execution plan: {execution_plan}"
        )

    # Plan B: Local Runtime
    if (
        prompt.count(start_marker) != 1
        or prompt.count(end_marker) != 1
    ):

        raise RuntimeError(
            "Invalid Docker runtime markers in workspace.md"
        )

    start = prompt.index(start_marker)
    end = prompt.index(end_marker)

    if end <= start:

        raise RuntimeError(
            "Invalid Docker runtime marker order"
        )

    local_prompt = LOCAL_RUNTIME_PROMPT_PATH.read_text(
        encoding="utf-8-sig"
    ).strip()

    if not local_prompt:

        raise RuntimeError(
            "Local Runtime prompt is empty"
        )

    return (
        prompt[:start].rstrip()
        + "\n\n"
        + local_prompt
        + "\n\n"
        + prompt[end + len(end_marker):].lstrip()
    )
# ==================================================
# 1. 构建 Workspace Agent
# ==================================================

def build_workspace_agent(
    model,
    backend,
    image_registry=None,
    task_execution=None,
    graph_checkpointer=None,
    recovery_messages=None,
    execution_trace=None,
):

    system_prompt = build_workspace_system_prompt(
        backend
    )

    middleware = list(
        build_workspace_context_middleware(
            model=model,
            backend=backend,
        )
    )

    # 保留原有多模态投影。
    if image_registry is not None:

        middleware = [
            MultimodalProjectionMiddleware(
                registry=image_registry,
                backend=backend,
            ),
            *middleware,
        ]

    if recovery_messages is not None:
        from services.workspace_checkpoint import WorkspaceRecoveryProjectionMiddleware

        middleware.insert(0, WorkspaceRecoveryProjectionMiddleware(recovery_messages))

    # 新增 Workspace 内部 PTC。
    middleware.extend([
        build_workspace_ptc_middleware(),
        WorkspacePTCVisibilityMiddleware(),
    ])
    if task_execution is not None:
        from services.workspace_checkpoint import WorkspaceCheckpointMiddleware

        middleware.append(WorkspaceCheckpointMiddleware(
            backend, task_execution, native=graph_checkpointer is not None,
        ))
    if execution_trace is not None:
        from services.execution_trace import WorkspaceExecutionMiddleware

        middleware.append(WorkspaceExecutionMiddleware(execution_trace))

    # 添加 Workspace PTC 专用指令。
    ptc_prompt = (
        BACKEND_DIR
        / "prompts"
        / "workspace_ptc.md"
    ).read_text(
        encoding="utf-8-sig"
    )

    # The runtime registry is the authority for exact JavaScript tool names.
    tool_names = ["tools." + name.split("_")[0] + "".join(part.capitalize() for part in name.split("_")[1:])
                  for name in get_workspace_ptc_tool_names()]
    system_prompt += "\n\n" + ptc_prompt.replace("{{PTC_TOOLS}}", "、".join(tool_names))

    return create_deep_agent(

        model=model,

        name="workspace-agent",

        system_prompt=system_prompt,

        backend=backend,

        middleware=middleware,

        skills=["/skills/"],

        tools=[build_read_text_file(backend)],

        subagents=[],

        checkpointer=graph_checkpointer if graph_checkpointer is not None else False,
    )


# ==================================================
# 2. 构造文件处理任务
# ==================================================


def build_workspace_message(
    task: str,
    filename: str | None = None,
    file_id: str | None = None,
    mode: str = "artifact",
    *,
    provider: str = "deepseek",
    image_attachment: dict | None = None,
) -> HumanMessage:

    # 源文件名称和远程文件 ID 必须同时存在，
    # 或者同时不存在。
    if provider == "deepseek":

        if (filename is None) != (file_id is None):

            raise ValueError(
                "filename and file_id must be provided together"
            )

        if image_attachment is not None:

            raise ValueError(
                "Unexpected local image attachment"
            )

    elif provider == "vllm":

        if file_id is not None:

            raise ValueError(
                "vLLM does not use remote file IDs"
            )

        if filename is None and image_attachment is not None:

            raise ValueError(
                "Image attachment requires a filename"
            )

    else:

        raise ValueError(
            f"Unsupported Workspace provider: {provider}"
        )

    if mode == "analysis":

        mode_prompt = (
            "当前任务模式：analysis。\n"
            "当前任务仅需要分析、理解或回答问题。\n"
            "如果模型已经能够可靠回答，"
            "可以直接返回分析结论。\n"
            "需要精确计算或检查原始文件时，"
            "可以自主调用 Sandbox 工具。\n"
            "不要求生成交付文件，"
            "不要为了完成任务而额外创建产物。"
        )

    elif mode == "artifact":

        mode_prompt = (
            "当前任务模式：artifact。\n"
            "必须真实执行必要的文件生成或处理操作，"
            "完成结果验证，"
            "并将最终交付文件保存到 /output/。\n"
            "仅返回代码或文字说明不能视为完成。"
        )

    else:

        raise ValueError(
            f"Unsupported workspace mode: {mode}"
        )

    # ==============================================
    # 1. 无源文件任务
    # ==============================================

    if filename is None:

        prompt = (
            f"用户任务：\n{task}\n\n"
            "当前任务没有指定原始输入文件。\n"
            "请根据用户提供的需求、数据和必要的历史上下文，"
            "自主完成计算或文件生成。\n"
            "不要假设 /input/ 中存在源文件，"
            "也不要编造不存在的文件。\n"
            "请根据用户任务按需选择合适的 Skill。\n\n"
            + mode_prompt
        )

        return HumanMessage(
            content=prompt,
        )
    # ==============================================
    # vLLM 本地源文件任务
    # ==============================================

    if provider == "vllm":

        prompt = (
            f"用户任务：\n{task}\n\n"
            f"上传文件名称：{filename}\n"
            f"Sandbox 原始文件路径："
            f"/input/{filename}\n\n"
            "原始文件已经存放在 Sandbox 中。\n"
        )

        if image_attachment is not None:

            prompt += (
                "图片通过原生视觉输入提供。\n"
                "模型看到的图片可能经过预处理。\n"
                "实际文件操作必须以 Sandbox 原始文件为准。\n"
            )

        else:

            prompt += (
                "当前文件未通过远程模型 Files API 上传。\n"
                "请根据文件类型按需使用 Sandbox 工具"
                "或 Python 代码读取真实文件内容。\n"
            )

        prompt += (
            "请根据用户任务按需选择合适的 Skill。\n\n"
            + mode_prompt
        )

        additional_kwargs = {}

        if image_attachment is not None:

            additional_kwargs[
                ATTACHMENT_KEY
            ] = image_attachment

        return HumanMessage(
            content=prompt,
            additional_kwargs=additional_kwargs,
        )
    # ==============================================
    # 2. 原有的源文件任务
    # ==============================================

    prompt = (
        f"用户任务：\n{task}\n\n"
        f"上传文件名称：{filename}\n"
        f"Sandbox 原始文件路径："
        f"/input/{filename}\n\n"
        "文件内容已通过模型文件 API 提供。\n"
        "如果输入为图片，模型看到的可能是预处理版本，"
        "实际文件操作必须以 Sandbox 中的原始文件为准。\n"
        "请根据用户任务按需选择合适的 Skill。\n\n"
        + mode_prompt
    )

    return HumanMessage(
        content=[
            {
                "type": "file",
                "file_id": file_id,
            },
            {
                "type": "text",
                "text": prompt,
            },
        ]
    )
