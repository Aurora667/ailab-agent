
"""AILab Main Agent.

Batch 1.1a:
- Integrate Consult and Modeling capabilities.
- Preserve Knowledge and Workspace Agent-as-Tool.
- Preserve MCP, Skills, PTC, Artifacts and HITL.
"""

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

from langchain.agents.middleware import (
    HumanInTheLoopMiddleware,
)

from settings import load_prompt, MODEL_NAME

# Consult capabilities
from tools.model_tools import (
    list_models,
    get_model_parameters,
    get_default_parameters,
    get_model_link,
)

# Modeling capabilities
from tools.data_tools import (
    inspect_dataset,
    preprocess_data,
)

from tools.validation_tools import (
    validate_config,
)

from tools.training_tools import (
    train_model,
)

# Existing Agent-as-Tool capabilities
from agents.knowledge_agent import (
    build_knowledge_agent_tool,
)

from tools.workspace_tools import (
    run_workspace_agent,
)

# MCP
from mcp_manager.function_05_middleware import (
    DynamicMCPMiddleware,
)

# Skills
from skill_manager.config import (
    SKILL_LIBRARY_DIR,
    SKILL_VIRTUAL_PATH,
)

from skill_manager.registry import (
    ensure_skill_library,
)


logger = logging.getLogger(__name__)


# ==================================================
# 1. Business capability groups
# ==================================================

CONSULT_TOOLS = (
    list_models,
    get_model_parameters,
    get_default_parameters,
    get_model_link,
)

MODELING_TOOLS = (
    inspect_dataset,
    preprocess_data,
    validate_config,
    train_model,
)


def get_business_tools():
    """Return the shared business tool registry."""

    return [
        *CONSULT_TOOLS,
        *MODELING_TOOLS,
    ]


# ==================================================
# 2. Resolve tool calling mode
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

    if mode not in ("native", "ptc"):
        raise ValueError(
            f"Unsupported tool calling mode: {mode}"
        )

    return mode


# ==================================================
# 3. Build Main Agent
# ==================================================

def build_main_agent(
    model,
    *,
    tool_calling_mode: str | None = None,
):

    calling_mode = resolve_tool_calling_mode(
        tool_calling_mode
    )

    logger.info(
        "[Main Agent] Tool calling mode: %s",
        calling_mode,
    )

    # ==============================================
    # 3.1 DeepAgents Harness Profile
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
    # 3.2 Skills backend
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
    # 3.3 Register business capabilities
    # ==============================================

    main_tools = get_business_tools()

    # Temporary Agent-as-Tool compatibility.
    # These will be migrated in later batches.

    main_tools.extend([
        build_knowledge_agent_tool(model),
        run_workspace_agent,
    ])

    logger.info(
        "[Main Agent] Registered tools: %s",
        [tool.name for tool in main_tools],
    )

    # ==============================================
    # 3.4 Shared middleware
    # ==============================================

    main_middleware = [
        DynamicMCPMiddleware(),

        HumanInTheLoopMiddleware(
            interrupt_on={
                "train_model": {
                    "allowed_decisions": [
                        "approve",
                        "reject",
                    ],
                },
            },
        ),
    ]

    system_prompt = load_prompt(
        "main_agent.md"
    )

    # ==============================================
    # 3.5 Optional PTC execution
    # ==============================================

    if calling_mode == "ptc":

        from ptc.registry import (
            get_enabled_ptc_tool_names,
        )

        from ptc.middleware import (
            build_ptc_middleware,
        )

        from ptc.artifact_bridge import (
            PTCArtifactMiddleware,
        )

        # HITL-protected tools must not be exposed
        # through PTC until interrupt/resume support
        # has been verified.

        allowed_ptc_tools = (
            get_enabled_ptc_tool_names()
        )

        if train_model.name in allowed_ptc_tools:
            raise RuntimeError(
                "train_model must not be exposed "
                "through PTC before HITL support "
                "has been verified."
            )

        main_middleware.extend([
            PTCArtifactMiddleware(),
            build_ptc_middleware(),
        ])

        system_prompt += (
            "\n\n"
            + load_prompt("main_agent_ptc.md")
        )

        logger.info(
            "[Main Agent] PTC middleware enabled"
        )

    # ==============================================
    # 3.6 Create Main Agent
    # ==============================================

    main_agent = create_deep_agent(
        model=model,

        name="ailab-main-agent",

        system_prompt=system_prompt,

        tools=main_tools,

        middleware=main_middleware,

        # No predefined business subagents.
        subagents=[],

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