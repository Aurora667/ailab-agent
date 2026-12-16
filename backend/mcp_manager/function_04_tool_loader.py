"""AILab MCP Tool Loader.

职责：
1. 读取已安装 MCP 服务。
2. 检查服务启用状态。
3. 检查用户及平台工具授权。
4. 从缓存 Schema 构建 LangChain Tool。
5. 为不同 MCP 服务提供工具名称隔离。

本模块不发起远程网络请求。
"""

import re
import hashlib

from langchain_core.tools import BaseTool

from .config import (
    APPROVED_MCP_ENDPOINTS,
    APPROVED_MCP_TOOLS,
)

from .schemas import (
    MCPServerConfig,
    MCPToolMetadata,
)

from .function_02_client import (
    build_cached_mcp_tool,
)

from .function_03_registry import (
    list_servers,
)


# ==================================================
# 1. MCP 工具名称前缀
# ==================================================

MCP_TOOL_PREFIX = "mcp_"


# ==================================================
# 2. 生成模型可用的工具名称
# ==================================================

def build_tool_name(
    server: MCPServerConfig,
    remote_tool_name: str,
) -> str:

    # 将特殊字符转换为下划线
    server_part = re.sub(
        r"[^a-zA-Z0-9_]",
        "_",
        server.name,
    ).lower()[:16]

    tool_part = re.sub(
        r"[^a-zA-Z0-9_]",
        "_",
        remote_tool_name,
    ).lower()[:30]

    # 避免不同名称规范化或截断后产生冲突
    identity = (
        f"{server.name.casefold()}\0"
        f"{server.url}\0"
        f"{remote_tool_name}"
    )

    suffix = hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()[:10]

    return (
        f"{MCP_TOOL_PREFIX}"
        f"{server_part}__"
        f"{tool_part}_{suffix}"
    )


# ==================================================
# 3. 构建单个 LangChain Tool
# ==================================================

def build_langchain_tool(
    server: MCPServerConfig,
    metadata: MCPToolMetadata,
) -> BaseTool:

    # 由 Client 层恢复 MCP Tool
    original_tool = build_cached_mcp_tool(
        server,
        metadata,
    )

    # 生成 Supervisor 使用的本地工具名称
    local_name = build_tool_name(
        server,
        metadata.name,
    )

    # 补充工具来源信息
    tool_metadata = {
        **(original_tool.metadata or {}),

        "source": "remote_mcp",

        "mcp_server": server.name,

        "mcp_remote_tool": metadata.name,

        "mcp_transport": server.transport,
    }

    # 只修改 LangChain 工具名称及元数据
    # Adapter 内部仍使用原始远程工具名称
    return original_tool.model_copy(
        update={
            "name": local_name,
            "metadata": tool_metadata,
        }
    )


# ==================================================
# 4. 动态加载全部已启用、已授权的 MCP Tools
# ==================================================

def load_enabled_mcp_tools(
    active_servers: set[str] | None = None,
) -> dict[str, BaseTool]:

    records = list_servers()

    tools: dict[str, BaseTool] = {}

    for record in records:

        server = record.config

        # ------------------------------------------
        # 渐进式披露：只构建已激活服务的工具
        # ------------------------------------------

        if (
            active_servers is not None
            and server.name.casefold()
            not in active_servers
        ):
            continue

        # ------------------------------------------
        # 服务级权限检查
        # ------------------------------------------

        if not record.enabled:
            continue

        if server.url not in APPROVED_MCP_ENDPOINTS:
            continue

        # ------------------------------------------
        # 工具级权限检查
        # ------------------------------------------

        platform_allowed = APPROVED_MCP_TOOLS.get(
            server.url,
            set(),
        )

        user_allowed = set(
            record.allowed_tools
        )

        effective_allowed = (
            platform_allowed & user_allowed
        )

        if not effective_allowed:
            continue

        # ------------------------------------------
        # 根据缓存构建已授权工具
        # ------------------------------------------

        for metadata in record.tools:

            if metadata.name not in effective_allowed:
                continue

            tool = build_langchain_tool(
                server,
                metadata,
            )

            if tool.name in tools:

                raise RuntimeError(
                    f"Duplicate MCP tool name: {tool.name}"
                )

            tools[tool.name] = tool

    return tools


# ==================================================
# 5. 查找当前仍然可用的 MCP Tool
# ==================================================

def get_enabled_mcp_tool(
    name: str,
    active_servers: set[str] | None = None,
) -> BaseTool | None:

    if not name.startswith(MCP_TOOL_PREFIX):
        return None

    tools = load_enabled_mcp_tools(
        active_servers=active_servers,
    )

    return tools.get(name)