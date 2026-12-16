"""AILab Programmatic Tool Calling registry."""

import os

from tools.model_tools import (
    list_models,
    get_model_parameters,
    get_default_parameters,
    get_model_link,
)

from tools.validation_tools import (
    validate_config,
)


PTC_TOOLS = (
    list_models,
    get_model_parameters,
    get_default_parameters,
    get_model_link,
    validate_config,
)


PTC_TOOL_NAMES = tuple(
    tool.name for tool in PTC_TOOLS
)


PTC_AGENT_TOOL_NAMES = (
    "query_knowledge_agent",
    "run_workspace_agent",
)


def get_ptc_tools():

    return list(PTC_TOOLS)


def get_ptc_tool_names():

    return list(PTC_TOOL_NAMES)


def get_enabled_ptc_tool_names():

    names = get_ptc_tool_names()

    if os.getenv("AILAB_PTC_ARTIFACTS") == "1":

        names.extend(
            PTC_AGENT_TOOL_NAMES
        )

    return names

# ==================================================
# Workspace Programmatic Tool Calling
# ==================================================

# ==================================================
# Workspace Programmatic Tool Calling
# ==================================================

WORKSPACE_PTC_TOOL_NAMES = (
    "ls",
    "write_file",
    "edit_file",
    "execute",
    "glob",
    "grep",
)


def get_workspace_ptc_tool_names():

    return list(WORKSPACE_PTC_TOOL_NAMES)

