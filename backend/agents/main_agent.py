"""AILab lightweight Native Main Agent."""

import logging

from deepagents import (
    create_deep_agent,
    HarnessProfile,
    GeneralPurposeSubagentProfile,
    register_harness_profile,
)

from deepagents.backends import (
    CompositeBackend,
    StateBackend,
    FilesystemBackend,
)

from deepagents.middleware.filesystem import (
    FilesystemPermission,
)

from settings import (
    load_prompt,
    get_model_profile_key,
)

from agents.modeling_agent import (
    build_modeling_agent,
)

from agents.knowledge_agent import (
    build_knowledge_agent_tool,
)

from tools.workspace_tools import (
    build_workspace_agent_tool,
)

from mcp_manager.function_05_middleware import (
    DynamicMCPMiddleware,
)

from skill_manager.config import (
    SKILL_LIBRARY_DIR,
    SKILL_VIRTUAL_PATH,
)

from skill_manager.registry import (
    ensure_skill_library,
)

from services.context_usage import ContextUsageSkillsMiddleware
from services.task_lifecycle import TaskLifecycleMiddleware


logger = logging.getLogger(__name__)


# ==================================================
# Build Main Agent
# ==================================================

def build_main_agent(
    model,
    *,
    tool_calling_mode: str | None = None,
    enable_workspace: bool = True,
    workspace_provider: str = "deepseek",
):

    if tool_calling_mode not in (None, "native"):

        raise ValueError(
            "Main Agent only supports native tool calling."
        )

    logger.info(
        "[Main Agent] Tool calling mode: native"
    )

    # ==============================================
    # 1. Harness profile
    # ==============================================

    profile_key = get_model_profile_key(model)

    logger.info(
        "[Main Agent] Harness profile: %s",
        profile_key,
    )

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

    # ==============================================
    # 2. Specialized agents
    # ==============================================

    modeling_agent = build_modeling_agent(
        model
    )

    knowledge_agent_tool = (
        build_knowledge_agent_tool(model)
    )

    # ==============================================
    # 3. Skills backend
    # ==============================================

    ensure_skill_library()

    skill_backend = FilesystemBackend(
        root_dir=str(SKILL_LIBRARY_DIR),
        virtual_mode=True,
    )

    backend = CompositeBackend(
        default=StateBackend(),
        routes={
            SKILL_VIRTUAL_PATH: skill_backend,
        },
    )

    # ==============================================
    # 4. Native tools
    # ==============================================

    main_tools = [
        knowledge_agent_tool,
    ]

    if enable_workspace:

        main_tools.append(
            build_workspace_agent_tool(
                provider=workspace_provider
            )
        )

    main_middleware = [
        TaskLifecycleMiddleware(["task", "query_knowledge_agent", "run_workspace_agent"]),
        DynamicMCPMiddleware(),
        ContextUsageSkillsMiddleware(
            backend=backend,
            sources=[SKILL_VIRTUAL_PATH],
        ),
    ]

    # ==============================================
    # 5. Create Main Agent
    # ==============================================
    system_prompt = load_prompt(
        "main_agent.md"
    )

    if not enable_workspace:
        system_prompt += """

    # 当前运行模式：纯文本模式

    当前模型暂不提供 Workspace 文件处理能力。

    即使前面的通用能力说明包含 Workspace Agent，
    该能力在当前运行模式中也不可用。

    可以执行普通文本问答、机器学习建模咨询、
    平台业务查询以及企业知识库检索。

    当用户要求读取附件、理解图片、修改文件、
    生成真实文件或执行 Workspace 任务时，
    应告知用户切换到 API 模式。

    不得声称已经读取、分析或生成真实文件。
    """
    main_agent = create_deep_agent(
        model=model,

        name="ailab-main-agent",

        system_prompt=system_prompt,

        tools=main_tools,

        middleware=main_middleware,

        subagents=[
            modeling_agent,
        ],

        backend=backend,

        skills=[
            SKILL_VIRTUAL_PATH,
        ],

        permissions=[
            FilesystemPermission(
                operations=["write"],
                paths=[
                    "/skills",
                    "/skills/**",
                ],
                mode="deny",
            ),
        ],
    )

    return main_agent
