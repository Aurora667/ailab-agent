"""AILab Remote MCP Management API."""

import logging
import secrets
import time

from threading import RLock

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from mcp_manager.config import (
    MAX_CONFIG_BYTES,
    DISCOVERY_TTL,
    MAX_PENDING_DISCOVERIES,
    APPROVED_MCP_ENDPOINTS,
)

from mcp_manager.schemas import (
    MCPServerConfig,
    MCPDiscoveryResult,
)

from mcp_manager.function_01_config_parser import (
    parse_mcp_config,
)

from mcp_manager.function_02_client import (
    test_connection,
)

from mcp_manager.function_03_registry import (
    list_servers,
    install_server,
    update_server,
    delete_server,
    selectable_tool_names,
)


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/mcp-manager",
    tags=["MCP Management"],
)


# ==================================================
# 1. 请求数据结构
# ==================================================

class ParseRequest(BaseModel):

    content: str = Field(
        min_length=1,
        max_length=MAX_CONFIG_BYTES,
    )


class InstallRequest(BaseModel):

    discovery_token: str = Field(
        min_length=1,
        max_length=128,
    )

    allowed_tools: list[str] = Field(
        max_length=100,
    )


class UpdateRequest(BaseModel):

    enabled: bool | None = None

    allowed_tools: list[str] | None = Field(
        default=None,
        max_length=100,
    )


# ==================================================
# 2. 临时工具发现缓存
# ==================================================

_PENDING: dict[
    str,
    tuple[float, MCPDiscoveryResult],
] = {}

_PENDING_LOCK = RLock()


def _prune_pending():

    now = time.monotonic()

    expired = [
        key

        for key, (deadline, _) in _PENDING.items()

        if deadline <= now
    ]

    for key in expired:
        _PENDING.pop(key, None)


def public_record(record) -> dict:

    data = record.model_dump(mode="json")

    data["selectable_tools"] = sorted(
        selectable_tool_names(
            record.config.url,
            record.tools,
        )
    )

    return data


# ==================================================
# 3. 查询已安装 MCP
# ==================================================

@router.get("")
def get_mcp_servers():

    return {
        "servers": [
            public_record(record)

            for record in list_servers()
        ]
    }


# ==================================================
# 4. JSON 配置解析
# ==================================================

@router.post("/parse")
def parse_config(request: ParseRequest):

    try:

        servers = parse_mcp_config(
            request.content
        )

    except ValueError as exc:

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    return {
        "servers": [
            {
                **server.model_dump(mode="json"),
                "approved": (
                    server.url
                    in APPROVED_MCP_ENDPOINTS
                ),
            }

            for server in servers
        ]
    }


# ==================================================
# 5. 测试远程连接
# ==================================================

@router.post("/discover")
async def discover_mcp(server: MCPServerConfig):

    if server.url not in APPROVED_MCP_ENDPOINTS:

        raise HTTPException(
            status_code=400,
            detail="MCP endpoint is not approved.",
        )

    try:

        result = await test_connection(server)

    except TimeoutError as exc:

        raise HTTPException(
            status_code=504,
            detail="MCP discovery timed out.",
        ) from exc

    except Exception as exc:

        logger.exception("MCP discovery failed")

        raise HTTPException(
            status_code=502,
            detail="Remote MCP connection failed.",
        ) from exc

    token = secrets.token_urlsafe(32)

    with _PENDING_LOCK:

        _prune_pending()

        if len(_PENDING) >= MAX_PENDING_DISCOVERIES:

            oldest = next(iter(_PENDING))

            _PENDING.pop(oldest, None)

        _PENDING[token] = (
            time.monotonic() + DISCOVERY_TTL,
            result,
        )

    return {
        **result.model_dump(mode="json"),

        "discovery_token": token,

        "selectable_tools": sorted(
            selectable_tool_names(
                server.url,
                result.tools,
            )
        ),
    }


# ==================================================
# 6. 确认安装
# ==================================================

@router.post("/install", status_code=201)
def install_mcp(request: InstallRequest):

    with _PENDING_LOCK:

        _prune_pending()

        pending = _PENDING.get(
            request.discovery_token
        )

        if pending is None:

            raise HTTPException(
                status_code=410,
                detail=(
                    "Discovery expired. "
                    "Please test the connection again."
                ),
            )

        _, discovery = pending

        try:

            record = install_server(
                discovery,
                request.allowed_tools,
            )

        except FileExistsError as exc:

            raise HTTPException(
                status_code=409,
                detail=str(exc),
            ) from exc

        except ValueError as exc:

            raise HTTPException(
                status_code=400,
                detail=str(exc),
            ) from exc

        _PENDING.pop(
            request.discovery_token,
            None,
        )

    return {
        "server": public_record(record),
    }


# ==================================================
# 7. 启用、禁用及工具授权
# ==================================================

@router.patch("/{name}")
def update_mcp(
    name: str,
    request: UpdateRequest,
):

    try:

        record = update_server(
            name=name,
            enabled=request.enabled,
            allowed_tools=request.allowed_tools,
        )

    except FileNotFoundError as exc:

        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except ValueError as exc:

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    return {
        "server": public_record(record),
    }


# ==================================================
# 8. 删除 MCP
# ==================================================

@router.delete("/{name}")
def remove_mcp(name: str):

    try:

        return delete_server(name)

    except FileNotFoundError as exc:

        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc