"""AILab MCP Data Schemas."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .config import MAX_SERVER_NAME_LENGTH


# ==================================================
# 1. MCP 服务标准配置
# ==================================================

class MCPServerConfig(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )

    name: str = Field(
        min_length=1,
        max_length=MAX_SERVER_NAME_LENGTH,
        pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$",
    )

    transport: Literal["streamable_http"] = (
        "streamable_http"
    )

    url: str = Field(
        min_length=1,
        max_length=2048,
    )


# ==================================================
# 2. MCP 工具元数据
# ==================================================

class MCPToolMetadata(BaseModel):

    name: str

    description: str = ""

    input_schema: dict


# ==================================================
# 3. MCP 工具发现结果
# ==================================================

class MCPDiscoveryResult(BaseModel):

    server: MCPServerConfig

    tools: list[MCPToolMetadata]

    discovery_ms: float


# ==================================================
# 4. 已安装 MCP 服务
# ==================================================

class InstalledMCPServer(BaseModel):

    config: MCPServerConfig

    enabled: bool = True

    allowed_tools: list[str] = Field(
        default_factory=list
    )

    installed_at: str

    updated_at: str