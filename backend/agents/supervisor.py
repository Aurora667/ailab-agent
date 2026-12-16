"""AILab Supervisor Agent."""

import logging
import os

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

from settings import load_prompt, MODEL_NAME

from tools.workspace_tools import (
    run_workspace_agent,
)

from mcp_manager.function_05_middleware import (
    DynamicMCPMiddleware,
)

from agents.consult_agent import (
    build_consult_agent,
)

from agents.modeling_agent import (
    build_modeling_agent,
)

from agents.knowledge_agent import (
    build_knowledge_agent_tool,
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
# 1. Resolve tool calling mode
# ==================================================

def resolve_tool_calling_mode(
    mode: str | None = None,
) -> str:

    if mode is None:

        mode = os.getenv(
            "AILAB_TOOL_CALLING_MODE",
            "native",
        )

    mode = mode.strip().lower()

    if mode not in (
        "native",
        "ptc",
    ):

        raise ValueError(
            f"Unsupported tool calling mode: {mode}"
        )

    return mode


# ==================================================
# 2. Build Supervisor
# ==================================================

def build_supervisor(
    model,
    *,
    tool_calling_mode: str | None = None,
):
    """创建 AILab Multi-Agent 系统的主 Agent。"""

    calling_mode = resolve_tool_calling_mode(
        tool_calling_mode
    )

    logger.info(
        "[Supervisor] Tool calling mode: %s",
        calling_mode,
    )

    # ==================================================
    # 3. DeepAgents Harness Profile
    # ==================================================

    register_harness_profile(
        f"deepseek:{MODEL_NAME}",

        HarnessProfile(
            general_purpose_subagent=(
                GeneralPurposeSubagentProfile(
                    enabled=False
                )
            )
        )
    )

    # ==================================================
    # 4. Original professional SubAgents
    # ==================================================

    consult_agent = build_consult_agent(model)

    modeling_agent = build_modeling_agent(model)

    knowledge_agent_tool = (
        build_knowledge_agent_tool(model)
    )

    # ==================================================
    # 5. Original Skills and Backend
    # ==================================================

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

    # ==================================================
    # 6. Base tools and middleware
    # ==================================================

    supervisor_tools = [
        knowledge_agent_tool,
        run_workspace_agent,
    ]

    supervisor_middleware = [
        DynamicMCPMiddleware(),
    ]

    system_prompt = load_prompt(
        "supervisor.md"
    )

    # ==================================================
    # 7. Optional Programmatic Tool Calling
    # ==================================================

    if calling_mode == "ptc":

        from ptc.registry import get_ptc_tools

        from ptc.middleware import (
            build_ptc_middleware,
        )

        from ptc.artifact_bridge import (
            PTCArtifactMiddleware,
        )

        supervisor_tools.extend(
            get_ptc_tools()
        )

        supervisor_middleware.extend([
            PTCArtifactMiddleware(),
            build_ptc_middleware(),
        ])

        system_prompt += (
            "\n\n"
            + load_prompt("supervisor_ptc.md")
        )

        logger.info(
            "[Supervisor] PTC middleware enabled"
        )

    # ==================================================
    # 8. Create Supervisor Agent
    # ==================================================

    supervisor = create_deep_agent(

        model=model,

        name="ailab-supervisor",

        middleware=supervisor_middleware,

        system_prompt=system_prompt,

        tools=supervisor_tools,

        subagents=[
            consult_agent,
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

    return supervisor