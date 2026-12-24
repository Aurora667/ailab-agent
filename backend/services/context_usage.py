"""Measure the context sent to the main Agent's model on each call."""

import logging
from math import floor

from deepagents.middleware.skills import SkillsMiddleware
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.messages.utils import count_tokens_approximately

from mcp_manager.function_04_tool_loader import MCP_TOOL_PREFIX
from mcp_manager.function_08_disclosure import ACTIVATION_TOOL_NAME
from settings import CONTEXT_WINDOW_TOKENS


logger = logging.getLogger(__name__)
CONTEXT_USAGE_KEY = "ailab_context_usage"


def _tool_category(name, args=None):
    if name == ACTIVATION_TOOL_NAME or name.startswith(MCP_TOOL_PREFIX):
        return "mcp"
    if args and any(
        isinstance(value, str) and value.startswith("/skills/")
        for value in args.values()
    ):
        return "skills"
    return "tools"


def _tool_name(tool):
    if isinstance(tool, dict):
        return tool.get("name") or tool.get("function", {}).get("name", "")
    return tool.name


def _system_tokens(request):
    return count_tokens_approximately(
        [request.system_message] if request.system_message else [],
    )


def _estimate_categories(before_skills, request):
    system_tokens = _system_tokens(request)
    base_system_tokens = min(_system_tokens(before_skills), system_tokens)
    counts = {
        "system": base_system_tokens,
        "tools": 0,
        "messages": 0,
        "mcp": 0,
        "skills": system_tokens - base_system_tokens,
    }
    original_tools = {_tool_name(tool) for tool in before_skills.tools}
    skill_tools = {_tool_name(tool) for tool in request.tools} - original_tools
    for tool in request.tools:
        name = _tool_name(tool)
        category = "skills" if name in skill_tools else _tool_category(name)
        counts[category] += count_tokens_approximately([], tools=[tool])

    call_categories = {}
    for message in request.messages:
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                name = call["name"]
                category = (
                    "skills" if name in skill_tools
                    else _tool_category(name, call["args"])
                )
                if call.get("id"):
                    call_categories[call["id"]] = category
        if isinstance(message, ToolMessage):
            category = call_categories.get(
                message.tool_call_id, _tool_category(message.name or ""),
            )
        else:
            category = "messages"
        counts[category] += count_tokens_approximately([message])
    return counts


def _make_snapshot(counts, usage):
    estimate = sum(counts.values())
    input_tokens = (usage or {}).get("input_tokens")
    measured = isinstance(input_tokens, int) and input_tokens > 0
    total = input_tokens if measured else estimate
    if measured and estimate:
        # Providers report the aggregate input count, but not its category
        # breakdown. Allocate that count proportionally to the estimates.
        exact = {key: value * total / estimate for key, value in counts.items()}
        counts = {key: floor(value) for key, value in exact.items()}
        remainder = total - sum(counts.values())
        for key in sorted(exact, key=lambda key: exact[key] - counts[key], reverse=True)[:remainder]:
            counts[key] += 1
    return {
        "capacity": CONTEXT_WINDOW_TOKENS,
        "input_tokens": total,
        "categories": counts,
        "measured": measured,
    }


class ContextUsageSkillsMiddleware(SkillsMiddleware):
    """Keep native skill injection and measure its final model request."""

    @property
    def name(self):
        return "SkillsMiddleware"

    def _capture(self, before_skills, request, response):
        try:
            counts = _estimate_categories(before_skills, request)
            for message in response.result:
                if isinstance(message, AIMessage):
                    message.response_metadata[CONTEXT_USAGE_KEY] = _make_snapshot(
                        counts, message.usage_metadata,
                    )
        except Exception:
            logger.exception("Unable to measure model context usage")
        return response

    def wrap_model_call(self, request, handler):
        def measure(final_request):
            response = handler(final_request)
            return self._capture(request, final_request, response)

        return super().wrap_model_call(request, measure)

    async def awrap_model_call(self, request, handler):
        async def measure(final_request):
            response = await handler(final_request)
            return self._capture(request, final_request, response)

        return await super().awrap_model_call(request, measure)
