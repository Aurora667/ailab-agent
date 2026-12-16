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
    MODEL_NAME,
)

from agents.modeling_agent import (
    build_modeling_agent,
)

from agents.knowledge_agent import (
    build_knowledge_agent_tool,
)

from tools.workspace_tools import (
    run_workspace_agent,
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


logger = logging.getLogger(__name__)


# ==================================================
# Build Main Agent
# ==================================================

def build_main_agent(
    model,
    *,
    tool_calling_mode: str | None = None,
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
        run_workspace_agent,
    ]

    main_middleware = [
        DynamicMCPMiddleware(),
    ]

    # ==============================================
    # 5. Create Main Agent
    # ==============================================

    main_agent = create_deep_agent(
        model=model,

        name="ailab-main-agent",

        system_prompt=load_prompt(
            "main_agent.md"
        ),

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