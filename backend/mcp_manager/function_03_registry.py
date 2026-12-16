"""AILab MCP Registry."""

import json
import os
import tempfile

from datetime import datetime, timezone
from threading import RLock

from .config import (
    MCP_REGISTRY_FILE,
    MAX_INSTALLED_SERVERS,
    APPROVED_MCP_ENDPOINTS,
    APPROVED_MCP_TOOLS,
)

from .schemas import (
    InstalledMCPServer,
    MCPDiscoveryResult,
    MCPToolMetadata,
)


# ==================================================
# 1. 持久化数据结构
# ==================================================

class MCPRecord(InstalledMCPServer):

    tools: list[MCPToolMetadata]


_LOCK = RLock()


def now_iso() -> str:

    return datetime.now(timezone.utc).isoformat()


# ==================================================
# 2. 读取持久化配置
# ==================================================

def _read_registry() -> dict[str, MCPRecord]:

    if not MCP_REGISTRY_FILE.exists():
        return {}

    data = json.loads(
        MCP_REGISTRY_FILE.read_text(
            encoding="utf-8"
        )
    )

    if data.get("schema_version") != 1:
        raise RuntimeError(
            "Unsupported MCP registry version."
        )

    return {
        name: MCPRecord.model_validate(record)

        for name, record in data["servers"].items()
    }


# ==================================================
# 3. 原子写入配置
# ==================================================

def _write_registry(
    records: dict[str, MCPRecord],
) -> None:

    root = MCP_REGISTRY_FILE.parent

    root.mkdir(
        parents=True,
        exist_ok=True,
    )

    data = {
        "schema_version": 1,
        "servers": {
            name: record.model_dump(mode="json")

            for name, record in records.items()
        },
    }

    temp_path = None

    try:

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=root,
            prefix="mcp-",
            suffix=".tmp",
            delete=False,
        ) as file:

            temp_path = file.name

            json.dump(
                data,
                file,
                ensure_ascii=False,
                indent=2,
            )

            file.flush()

            os.fsync(file.fileno())

        os.replace(
            temp_path,
            MCP_REGISTRY_FILE,
        )

    finally:

        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


# ==================================================
# 4. 校验工具授权
# ==================================================

def selectable_tool_names(
    url: str,
    tools: list[MCPToolMetadata],
) -> set[str]:

    discovered = {
        tool.name for tool in tools
    }

    approved = APPROVED_MCP_TOOLS.get(
        url,
        set(),
    )

    if url not in APPROVED_MCP_ENDPOINTS:
        return set()

    return discovered & approved


def validate_allowed_tools(
    url: str,
    tools: list[MCPToolMetadata],
    allowed_tools: list[str],
) -> list[str]:

    selectable = selectable_tool_names(
        url,
        tools,
    )

    requested = set(allowed_tools)

    if not requested.issubset(selectable):

        raise ValueError(
            "One or more tools are not authorized."
        )

    return sorted(requested)


# ==================================================
# 5. 获取已安装 MCP
# ==================================================

def list_servers() -> list[MCPRecord]:

    with _LOCK:

        return list(
            _read_registry().values()
        )


def get_server(name: str) -> MCPRecord:

    with _LOCK:

        records = _read_registry()

        key = name.casefold()

        if key not in records:

            raise FileNotFoundError(
                "MCP server not found."
            )

        return records[key]


# ==================================================
# 6. 安装 MCP
# ==================================================

def install_server(
    discovery: MCPDiscoveryResult,
    allowed_tools: list[str],
) -> MCPRecord:

    config = discovery.server

    if config.url not in APPROVED_MCP_ENDPOINTS:

        raise ValueError(
            "MCP endpoint has not been approved."
        )

    allowed = validate_allowed_tools(
        config.url,
        discovery.tools,
        allowed_tools,
    )

    if not allowed:

        raise ValueError(
            "Please authorize at least one tool."
        )

    with _LOCK:

        records = _read_registry()

        key = config.name.casefold()

        if key in records:

            raise FileExistsError(
                "MCP server already installed."
            )

        if len(records) >= MAX_INSTALLED_SERVERS:

            raise ValueError(
                "Too many installed MCP servers."
            )

        # 避免同一地址被重复安装
        if any(
            record.config.url == config.url

            for record in records.values()
        ):

            raise FileExistsError(
                "MCP endpoint already installed."
            )

        timestamp = now_iso()

        record = MCPRecord(
            config=config,
            enabled=True,
            allowed_tools=allowed,
            installed_at=timestamp,
            updated_at=timestamp,
            tools=discovery.tools,
        )

        records[key] = record

        _write_registry(records)

        return record


# ==================================================
# 7. 修改启用状态和工具权限
# ==================================================

def update_server(
    name: str,
    enabled: bool | None = None,
    allowed_tools: list[str] | None = None,
) -> MCPRecord:

    with _LOCK:

        records = _read_registry()

        key = name.casefold()

        if key not in records:

            raise FileNotFoundError(
                "MCP server not found."
            )

        record = records[key]

        if enabled is not None:

            if (
                enabled
                and record.config.url
                not in APPROVED_MCP_ENDPOINTS
            ):

                raise ValueError(
                    "MCP endpoint is no longer approved."
                )

            record.enabled = enabled

        if allowed_tools is not None:

            record.allowed_tools = validate_allowed_tools(
                record.config.url,
                record.tools,
                allowed_tools,
            )

        record.updated_at = now_iso()

        records[key] = record

        _write_registry(records)

        return record


# ==================================================
# 8. 卸载 MCP
# ==================================================

def delete_server(name: str) -> dict:

    with _LOCK:

        records = _read_registry()

        key = name.casefold()

        if key not in records:

            raise FileNotFoundError(
                "MCP server not found."
            )

        record = records.pop(key)

        _write_registry(records)

        return {
            "name": record.config.name,
            "deleted": True,
        }