"""AILab MCP Configuration Parser.

将不同客户端的 JSON 配置转换为统一的
MCPServerConfig 数据结构。
"""

import json

from urllib.parse import urlsplit

from .config import (
    MAX_CONFIG_BYTES,
    MAX_IMPORT_SERVERS,
    SUPPORTED_TRANSPORT_ALIASES,
    MCP_TRANSPORT,
)

from .schemas import MCPServerConfig


# ==================================================
# 1. 防止 JSON 中出现重复字段
# ==================================================

def reject_duplicate_keys(pairs):

    result = {}

    for key, value in pairs:

        if key in result:

            raise ValueError(
                f"Duplicate JSON key: {key}"
            )

        result[key] = value

    return result


def reject_invalid_constant(value):

    raise ValueError(
        f"Invalid JSON constant: {value}"
    )


# ==================================================
# 2. 解析 JSON 文本
# ==================================================

def load_json_config(content: str) -> dict:

    if not isinstance(content, str):

        raise ValueError(
            "MCP config must be a JSON string."
        )

    if len(content.encode("utf-8")) > MAX_CONFIG_BYTES:

        raise ValueError(
            "MCP configuration is too large."
        )

    content = content.strip().lstrip("\ufeff").strip()

    if not content:

        raise ValueError(
            "MCP configuration cannot be empty."
        )

    try:

        config = json.loads(

            content,

            object_pairs_hook=reject_duplicate_keys,

            parse_constant=reject_invalid_constant,

        )

    except json.JSONDecodeError as exc:

        raise ValueError(
            f"Invalid JSON at line {exc.lineno}, "
            f"column {exc.colno}."
        ) from exc

    if not isinstance(config, dict):

        raise ValueError(
            "MCP configuration must be a JSON object."
        )

    return config


# ==================================================
# 3. 提取 MCP 服务集合
# ==================================================

def extract_servers(config: dict) -> dict:

    wrapper_keys = [

        key

        for key in ("mcpServers", "servers")

        if key in config

    ]

    if len(wrapper_keys) > 1:

        raise ValueError(
            "Ambiguous MCP configuration."
        )

    if wrapper_keys:

        wrapper = wrapper_keys[0]

        if set(config) != {wrapper}:

            raise ValueError(
                "Additional top-level fields "
                "are not supported."
            )

        servers = config[wrapper]

    else:

        # LangChain Adapter 格式
        servers = config

    if not isinstance(servers, dict):

        raise ValueError(
            "MCP servers must be a JSON object."
        )

    if not servers:

        raise ValueError(
            "No MCP servers found."
        )

    if len(servers) > MAX_IMPORT_SERVERS:

        raise ValueError(
            "Too many MCP servers."
        )

    return servers


# ==================================================
# 4. 统一传输协议
# ==================================================

def normalize_transport(config: dict) -> str:

    transports = []

    for field in ("transport", "type"):

        if field not in config:
            continue

        value = config[field]

        if not isinstance(value, str):

            raise ValueError(
                "Invalid MCP transport."
            )

        value = value.strip().lower()

        if value not in SUPPORTED_TRANSPORT_ALIASES:

            raise ValueError(
                "Only Streamable HTTP MCP "
                "is currently supported."
            )

        transports.append(value)

    # 没有指定 type 或 transport 时，
    # 根据当前项目策略默认采用 Streamable HTTP
    return MCP_TRANSPORT


# ==================================================
# 5. 校验远程 URL 的基本格式
# ==================================================

def validate_remote_url(url: str) -> str:

    if not isinstance(url, str):

        raise ValueError(
            "MCP URL must be a string."
        )

    url = url.strip()

    if not url or len(url) > 2048:

        raise ValueError(
            "Invalid MCP URL length."
        )

    if any(
        char.isspace()
        or ord(char) < 32
        or char == "\\"
        for char in url
    ):

        raise ValueError(
            "Invalid characters in MCP URL."
        )

    try:

        parsed = urlsplit(url)

        port = parsed.port

    except ValueError as exc:

        raise ValueError(
            "Invalid MCP URL."
        ) from exc

    if parsed.scheme != "https":

        raise ValueError(
            "Only HTTPS MCP URLs are supported."
        )

    if not parsed.hostname:

        raise ValueError(
            "Missing MCP hostname."
        )

    if (
        parsed.username is not None
        or parsed.password is not None
    ):

        raise ValueError(
            "Credentials in MCP URLs are forbidden."
        )

    if parsed.query or parsed.fragment:

        raise ValueError(
            "URL query parameters and fragments "
            "are not supported."
        )

    if port not in (None, 443):

        raise ValueError(
            "Only standard HTTPS ports are supported."
        )

    return url


# ==================================================
# 6. 解析单个 MCP Server
# ==================================================

def parse_server(
    name: str,
    config: dict,
) -> MCPServerConfig:

    if not isinstance(config, dict):

        raise ValueError(
            f"Invalid server configuration: {name}"
        )

    # 当前版本明确禁止 Stdio
    if any(
        field in config
        for field in (
            "command",
            "args",
            "env",
            "cwd",
        )
    ):

        raise ValueError(
            f"Stdio MCP is not supported: {name}"
        )

    supported_fields = {
        "type",
        "transport",
        "url",
        "serverUrl",
        "headers",
    }

    unsupported = set(config) - supported_fields

    if unsupported:

        raise ValueError(
            "Unsupported configuration fields: "
            + ", ".join(sorted(unsupported))
        )

    # 当前先支持不需要认证的公开 MCP
    if "headers" in config and config["headers"] != {}:

        raise ValueError(
            "Authenticated MCP services "
            "are not supported yet."
        )

    transport = normalize_transport(config)

    urls = [

        validate_remote_url(config[field])

        for field in ("url", "serverUrl")

        if field in config

    ]

    if not urls:

        raise ValueError(
            f"Missing MCP URL: {name}"
        )

    if len(set(urls)) != 1:

        raise ValueError(
            f"Conflicting MCP URLs: {name}"
        )

    return MCPServerConfig(

        name=name,

        transport=transport,

        url=urls[0],

    )


# ==================================================
# 7. 对外统一解析入口
# ==================================================

def parse_mcp_config(
    content: str,
) -> list[MCPServerConfig]:

    config = load_json_config(content)

    servers = extract_servers(config)

    results = []

    seen_names = set()

    for name, server_config in servers.items():

        normalized_name = name.casefold()

        if normalized_name in seen_names:

            raise ValueError(
                f"Duplicate MCP server name: {name}"
            )

        seen_names.add(normalized_name)

        server = parse_server(
            name,
            server_config,
        )

        results.append(server)

    return results