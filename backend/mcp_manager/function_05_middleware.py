"""AILab Dynamic MCP Middleware.

1. 每轮运行初始化 MCP 激活状态。
2. 向模型披露简短的 MCP 服务目录。
3. Agent 自主调用 activate_mcp。
4. 根据激活状态动态加载 Tool Schema。
5. 实际执行前重新校验权限。
6. 单次独立 MCP Session。

不包含调用预算和结果压缩。
"""

import asyncio
import logging
import time

from langchain.agents.middleware import (
    AgentMiddleware,
    ModelRequest,
    ModelResponse,
    ToolCallRequest,
)

from langchain_core.messages import ToolMessage

from langgraph.errors import GraphBubbleUp

from langgraph.types import Overwrite

from .config import MCP_CALL_TIMEOUT

from .function_04_tool_loader import (
    MCP_TOOL_PREFIX,
    load_enabled_mcp_tools,
    get_enabled_mcp_tool,
)

from .function_08_disclosure import (
    MCPDisclosureState,
    ACTIVATION_TOOL_NAME,
    activate_mcp,
    get_active_servers,
    build_mcp_catalog,
    build_activation_tool,
)


logger = logging.getLogger(__name__)


class DynamicMCPMiddleware(
    AgentMiddleware
):

    # ==================================================
    # 1. 注册自定义 State 和本地激活工具
    # ==================================================

    state_schema = MCPDisclosureState

    tools = [
        activate_mcp,
    ]


    # ==================================================
    # 2. 每次新的 Agent Run 初始化激活状态
    # ==================================================

    async def abefore_agent(
        self,
        state: MCPDisclosureState,
        runtime,
    ):

        logger.info(
            "[MCP Disclosure] New Agent Run. "
            "Reset active servers."
        )

        return {

            "mcp_active_servers": Overwrite(
                value=[]
            ),

        }


    # ==================================================
    # 3. 在模型调用之前按需披露工具
    # ==================================================

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler,
    ) -> ModelResponse:

        # ----------------------------------------------
        # 获取原有 Agent 工具
        # ----------------------------------------------

        activation_available = any(

            getattr(item, "name", None)
            == ACTIVATION_TOOL_NAME

            for item in request.tools

        )

        native_tools = [

            item

            for item in request.tools

            if getattr(item, "name", None)
            != ACTIVATION_TOOL_NAME

        ]

        # ----------------------------------------------
        # 读取当前运行的激活状态
        # ----------------------------------------------

        active_servers = get_active_servers(
            request.state
        )

        try:

            # 读取本地服务目录
            catalog = await asyncio.to_thread(
                build_mcp_catalog
            )

            # 只构建已经激活的远程工具
            mcp_tools = await asyncio.to_thread(

                load_enabled_mcp_tools,

                active_servers=active_servers,

            )

            # 构建当前可见的激活工具
            activation_tool = (
                build_activation_tool(
                    catalog,
                    active_servers,
                )
                if activation_available
                else None
            )

        except Exception:

            logger.exception(
                "[MCP Disclosure] "
                "Failed to load MCP capabilities."
            )

            # MCP 加载失败不影响原有 Agent
            return await handler(

                request.override(
                    tools=native_tools
                )

            )

        # ----------------------------------------------
        # 保留所有原有工具
        # ----------------------------------------------

        updated_tools = [
            *native_tools,
        ]

        # 如果还有可激活的服务，
        # 模型就能看到 activate_mcp
        if activation_tool is not None:

            updated_tools.append(
                activation_tool
            )

        # ----------------------------------------------
        # 防止远程工具与原有工具名称冲突
        # ----------------------------------------------

        existing_names = {

            item.name

            for item in updated_tools

            if hasattr(item, "name")

        }

        collisions = (
            existing_names & set(mcp_tools)
        )

        if collisions:

            raise RuntimeError(
                f"MCP tool name collision: {collisions}"
            )

        # ----------------------------------------------
        # 追加已经激活的远程工具
        # ----------------------------------------------

        updated_tools.extend(
            mcp_tools.values()
        )

        logger.info(

            "[MCP Disclosure] "
            "catalog=%s active=%s "
            "activation_visible=%s "
            "exposed_remote_tools=%s",

            list(catalog),

            sorted(active_servers),

            activation_tool is not None,

            list(mcp_tools),

        )

        return await handler(

            request.override(
                tools=updated_tools
            )

        )


    # ==================================================
    # 4. 构建错误 ToolMessage
    # ==================================================

    @staticmethod
    def _error_message(
        request: ToolCallRequest,
        content: str,
    ) -> ToolMessage:

        return ToolMessage(

            name=request.tool_call["name"],

            tool_call_id=request.tool_call["id"],

            content=content,

            status="error",

        )


    # ==================================================
    # 5. 执行 MCP Tool
    # ==================================================

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler,
    ):

        tool_name = request.tool_call["name"]

        # ----------------------------------------------
        # 原有工具及 activate_mcp：
        # 交给 LangChain 正常执行
        # ----------------------------------------------

        if not tool_name.startswith(
            MCP_TOOL_PREFIX
        ):

            return await handler(request)

        # mcp_ 前缀保留给动态远程工具
        if request.tool is not None:

            return self._error_message(
                request,
                "Unexpected registered tool "
                "in MCP namespace.",
            )

        # ----------------------------------------------
        # 读取当前激活状态
        # ----------------------------------------------

        active_servers = get_active_servers(
            request.state
        )

        if not active_servers:

            return self._error_message(

                request,

                "No MCP service is activated. "
                "Call activate_mcp first.",

            )

        # ----------------------------------------------
        # 重新检查服务激活与用户授权
        # ----------------------------------------------

        try:

            tool = await asyncio.to_thread(

                get_enabled_mcp_tool,

                tool_name,

                active_servers=active_servers,

            )

        except Exception:

            logger.exception(
                "[MCP] Tool lookup failed: %s",
                tool_name,
            )

            return self._error_message(
                request,
                "Unable to load the MCP tool.",
            )

        if tool is None:

            return self._error_message(

                request,

                "This MCP tool is unavailable. "
                "Its service may not be activated, "
                "or may have been disabled, deleted, "
                "or had its authorization revoked.",

            )

        # ----------------------------------------------
        # 开始实际远程调用
        # ----------------------------------------------

        start = time.perf_counter()

        metadata = tool.metadata or {}

        logger.info(

            "[MCP] Calling server=%s tool=%s",

            metadata.get("mcp_server"),

            metadata.get("mcp_remote_tool"),

        )

        try:

            result = await asyncio.wait_for(

                handler(
                    request.override(tool=tool)
                ),

                timeout=MCP_CALL_TIMEOUT,

            )

            elapsed_ms = (
                time.perf_counter() - start
            ) * 1000

            logger.info(

                "[MCP] Finished tool=%s "
                "status=%s latency_ms=%.2f",

                tool_name,

                getattr(
                    result,
                    "status",
                    "unknown",
                ),

                elapsed_ms,

            )

            return result

        # 保留 LangGraph 中断机制
        except GraphBubbleUp:

            raise

        except TimeoutError:

            logger.warning(
                "[MCP] Tool timed out: %s",
                tool_name,
            )

            return self._error_message(
                request,
                "Remote MCP tool execution timed out.",
            )

        except Exception:

            logger.exception(
                "[MCP] Tool execution failed: %s",
                tool_name,
            )

            return self._error_message(
                request,
                "Remote MCP tool execution failed. "
                "Please check service availability.",
            )