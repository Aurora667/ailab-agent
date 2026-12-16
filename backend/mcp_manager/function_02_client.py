"""AILab Remote MCP Client.

采用默认无状态连接模式：

1. 工具发现时建立临时 Session。
2. 每次工具调用建立独立 Session。
3. 调用完成后由 Adapter 释放资源。
4. 不维护长期活动连接。
"""
from mcp.types import Tool as MCPTool

from langchain_mcp_adapters.tools import (
    convert_mcp_tool_to_langchain_tool,
)
import asyncio
import copy
import time

from uuid import uuid4

from langchain_core.tools import BaseTool

from langchain_core.messages import ToolMessage

from langchain_mcp_adapters.client import (
    MultiServerMCPClient,
)

from .config import (
    MCP_DISCOVERY_TIMEOUT,
    MCP_CALL_TIMEOUT,
    MAX_TOOLS_PER_SERVER,
    APPROVED_MCP_ENDPOINTS,
)

from .schemas import (
    MCPServerConfig,
    MCPToolMetadata,
    MCPDiscoveryResult,
)


# ==================================================
# 1. 创建 MCP Client
# ==================================================

def create_mcp_client(
    server: MCPServerConfig,
) -> MultiServerMCPClient:

    # 在真正发起网络请求前进行可信地址检查
    if server.url not in APPROVED_MCP_ENDPOINTS:

        raise ValueError(
            "MCP endpoint has not been approved."
        )

    config = {

        server.name: {

            "transport": server.transport,

            "url": server.url,

        }

    }

    return MultiServerMCPClient(config)


# ==================================================
# 2. 自动发现远程 MCP Tools
# ==================================================

async def discover_tools(
    server: MCPServerConfig,
) -> list[BaseTool]:

    client = create_mcp_client(server)

    tools = await asyncio.wait_for(

        client.get_tools(),

        timeout=MCP_DISCOVERY_TIMEOUT,

    )

    if not tools:

        raise RuntimeError(
            f"No tools discovered from {server.name}."
        )

    if len(tools) > MAX_TOOLS_PER_SERVER:

        raise RuntimeError(
            f"Too many tools returned by {server.name}."
        )

    names = [tool.name for tool in tools]

    if len(names) != len(set(names)):

        raise RuntimeError(
            "Duplicate tool names returned by server."
        )

    return tools


# ==================================================
# 3. 提取可序列化的工具元数据
# ==================================================

def extract_tool_metadata(
    tool: BaseTool,
) -> MCPToolMetadata:

    schema = tool.args_schema

    # MCP Adapter 通常直接使用 JSON Schema
    if isinstance(schema, dict):

        input_schema = copy.deepcopy(schema)

    else:

        # 兼容 Pydantic Schema
        input_schema = (
            tool.get_input_schema().model_json_schema()
        )

    return MCPToolMetadata(

        name=tool.name,

        description=tool.description or "",

        input_schema=input_schema,

    )


# ==================================================
# 4. MCP 服务连接测试
# ==================================================

async def test_connection(
    server: MCPServerConfig,
) -> MCPDiscoveryResult:

    start = time.perf_counter()

    tools = await discover_tools(server)

    metadata = [

        extract_tool_metadata(tool)

        for tool in tools

    ]

    elapsed_ms = (
        time.perf_counter() - start
    ) * 1000

    return MCPDiscoveryResult(

        server=server,

        tools=metadata,

        discovery_ms=round(elapsed_ms, 2),

    )


# ==================================================
# 5. 单次 MCP 工具调用
# ==================================================

async def invoke_mcp_tool(
    tool: BaseTool,
    arguments: dict,
    tool_call_id: str | None = None,
) -> ToolMessage:

    call_id = (
        tool_call_id
        or f"mcp-{uuid4().hex}"
    )

    # 默认情况下，Adapter 在这里建立独立 Session
    result = await asyncio.wait_for(

        tool.ainvoke({

            "name": tool.name,

            "args": arguments,

            "id": call_id,

            "type": "tool_call",

        }),

        timeout=MCP_CALL_TIMEOUT,

    )

    # 使用完整 ToolCall 格式调用，
    # 应当获得 LangChain ToolMessage
    if not isinstance(result, ToolMessage):

        raise RuntimeError(
            "Unexpected MCP tool result type."
        )

    return result
# ==================================================
# 6. 根据缓存 Schema 重建 MCP Tool
# ==================================================

def build_cached_mcp_tool(
    server: MCPServerConfig,
    metadata: MCPToolMetadata,
) -> BaseTool:
    """根据本地缓存构建 MCP Tool，不发起网络请求。"""

    # 复用现有 Client 创建逻辑
    # 同时执行可信远程地址校验
    client = create_mcp_client(server)

    # 获取 Adapter 所需的连接配置
    connection = client.connections[server.name]

    # 根据本地缓存恢复 MCP 协议工具定义
    mcp_tool = MCPTool(
        name=metadata.name,
        description=metadata.description,
        inputSchema=copy.deepcopy(
            metadata.input_schema
        ),
    )

    # 不传入活动 Session
    # Adapter 将在实际调用时建立临时连接
    return convert_mcp_tool_to_langchain_tool(
        session=None,
        tool=mcp_tool,
        connection=connection,
        server_name=server.name,
    )