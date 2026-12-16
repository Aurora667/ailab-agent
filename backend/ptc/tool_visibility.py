"""Restrict model-facing tools in Workspace PTC mode."""

import logging

from langchain.agents.middleware import (
    AgentMiddleware,
    ModelRequest,
)


logger = logging.getLogger(__name__)


class WorkspacePTCVisibilityMiddleware(AgentMiddleware):

    MODEL_VISIBLE_TOOLS = frozenset({
        "run_code",
        "read_file",
    })

    @staticmethod
    def get_tool_name(tool):

        if isinstance(tool, dict):
            return tool.get("name")

        return getattr(tool, "name", None)

    def filter_request(self, request: ModelRequest):

        original_tools = list(request.tools)

        visible_tools = [
            tool
            for tool in original_tools
            if self.get_tool_name(tool)
            in self.MODEL_VISIBLE_TOOLS
        ]

        visible_names = {
            self.get_tool_name(tool)
            for tool in visible_tools
        }

        if "run_code" not in visible_names:

            raise RuntimeError(
                "Workspace PTC is enabled, "
                "but run_code is unavailable."
            )

        logger.info(
            "[Workspace PTC Visibility] visible=%s, hidden=%s",
            sorted(visible_names),
            [
                self.get_tool_name(tool)
                for tool in original_tools
                if self.get_tool_name(tool)
                not in self.MODEL_VISIBLE_TOOLS
            ],
        )

        return request.override(
            tools=visible_tools
        )

    def wrap_model_call(self, request, handler):

        return handler(
            self.filter_request(request)
        )

    async def awrap_model_call(self, request, handler):

        return await handler(
            self.filter_request(request)
        )

class PTCOnlyVisibilityMiddleware(AgentMiddleware):
    """Expose only the PTC interpreter to the model."""

    def __init__(self, tool_name="run_code"):

        super().__init__()

        self.tool_name = tool_name

    def filter_request(self, request):

        visible = [
            tool
            for tool in request.tools
            if getattr(tool, "name", None)
            == self.tool_name
        ]

        if len(visible) != 1:

            raise RuntimeError(
                f"Expected exactly one "
                f"{self.tool_name} tool."
            )

        logger.info(
            "[PTC Visibility] Model tools: %s",
            [tool.name for tool in visible],
        )

        return request.override(
            tools=visible
        )

    def wrap_model_call(self, request, handler):

        return handler(
            self.filter_request(request)
        )

    async def awrap_model_call(
        self,
        request,
        handler,
    ):

        return await handler(
            self.filter_request(request)
        )