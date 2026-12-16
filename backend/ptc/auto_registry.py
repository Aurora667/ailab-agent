"""Automatic PTC tool discovery for AILab agents."""

import logging
from threading import RLock

from langchain_core.tools import BaseTool
from langchain_quickjs import CodeInterpreterMiddleware


logger = logging.getLogger(__name__)


class AutoPTCMiddleware(CodeInterpreterMiddleware):
    """Expose the current agent's registered tools to QuickJS."""

    def __init__(
        self,
        *,
        tool_name="run_code",
        subagents=False,
        **kwargs,
    ):

        if not hasattr(
            CodeInterpreterMiddleware,
            "_prepare_for_call",
        ):
            raise RuntimeError(
                "Unsupported langchain-quickjs version: "
                "_prepare_for_call is unavailable."
            )

        self._auto_tool_name = tool_name
        self._auto_subagents = subagents
        self._discovery_lock = RLock()

        super().__init__(
            tool_name=tool_name,
            ptc=[],
            subagents=subagents,
            **kwargs,
        )

    def _discover_tools(self, request):

        names = []

        for tool in request.tools:

            if not isinstance(tool, BaseTool):
                raise RuntimeError(
                    "PTC received an unsupported tool type: "
                    f"{type(tool).__name__}"
                )

            name = tool.name

            # Do not recursively expose the interpreter.
            if name == self._auto_tool_name:
                continue

            # QuickJS reserves task() for its native
            # subagent dispatch mechanism.
            if name == "task":

                if not self._auto_subagents:
                    raise RuntimeError(
                        "Native task tool is registered, "
                        "but QuickJS subagents are disabled."
                    )

                continue

            if name not in names:
                names.append(name)

        return names

    def _prepare_for_call(
        self,
        request,
        *args,
        **kwargs,
    ):

        names = self._discover_tools(request)

        logger.info(
            "[PTC Discovery] Registered tools: %s",
            names,
        )

        # The upstream discovery hook is synchronous.
        # Serialize temporary configuration changes.
        with self._discovery_lock:

            previous = self._ptc

            try:

                self._ptc = names

                return super()._prepare_for_call(
                    request,
                    *args,
                    **kwargs,
                )

            finally:

                self._ptc = previous