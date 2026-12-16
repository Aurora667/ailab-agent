"""AILab QuickJS Programmatic Tool Calling middleware."""

import logging

from ptc.registry import (
    get_enabled_ptc_tool_names,
    get_workspace_ptc_tool_names,
)


logger = logging.getLogger(__name__)


# ==================================================
# 1. Supervisor PTC
# ==================================================

def build_ptc_middleware():

    from langchain_quickjs import (
        CodeInterpreterMiddleware,
    )

    allowed_tools = get_enabled_ptc_tool_names()

    logger.info(
        "[Supervisor PTC] Enabled tools: %s",
        allowed_tools,
    )

    return CodeInterpreterMiddleware(

        tool_name="run_code",

        ptc=allowed_tools,

        subagents=False,

        mode="call",

        timeout=10.0,

        memory_limit=64 * 1024 * 1024,

        max_ptc_calls=20,

        max_result_chars=8000,
    )


# ==================================================
# 2. Workspace PTC
# ==================================================

def build_workspace_ptc_middleware():

    from langchain_quickjs import (
        CodeInterpreterMiddleware,
    )

    allowed_tools = get_workspace_ptc_tool_names()

    logger.info(
        "[Workspace PTC] Enabled tools: %s",
        allowed_tools,
    )

    return CodeInterpreterMiddleware(

        tool_name="run_code",

        ptc=allowed_tools,

        subagents=False,

        mode="call",

        timeout=10.0,

        memory_limit=64 * 1024 * 1024,

        max_ptc_calls=20,

        max_result_chars=8000,
    )
# ==================================================
# Unified AILab PTC Middleware
# ==================================================

from ptc.auto_registry import AutoPTCMiddleware

from ptc.tool_visibility import (
    PTCOnlyVisibilityMiddleware,
)

from ptc.config import (
    PTC_TOOL_NAME,
    PTC_MODE,
    PTC_TIMEOUT_SECONDS,
    PTC_MEMORY_LIMIT,
    PTC_MAX_CALLS,
    PTC_MAX_RESULT_CHARS,
)


def build_ptc_stack(
    *,
    subagents=False,
):

    interpreter = AutoPTCMiddleware(

        tool_name=PTC_TOOL_NAME,

        subagents=subagents,

        mode=PTC_MODE,

        timeout=PTC_TIMEOUT_SECONDS,

        memory_limit=PTC_MEMORY_LIMIT,

        max_ptc_calls=PTC_MAX_CALLS,

        max_result_chars=PTC_MAX_RESULT_CHARS,
    )

    visibility = PTCOnlyVisibilityMiddleware(
        tool_name=PTC_TOOL_NAME,
    )

    return [
        interpreter,
        visibility,
    ]