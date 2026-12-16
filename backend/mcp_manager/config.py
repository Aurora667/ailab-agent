"""AILab MCP Manager Configuration."""

from pathlib import Path


# ==================================================
# 1. 项目路径
# ==================================================

MCP_DIR = Path(__file__).resolve().parent

BACKEND_DIR = MCP_DIR.parent

PROJECT_DIR = BACKEND_DIR.parent


# ==================================================
# 2. MCP 持久化目录
# ==================================================

MCP_LIBRARY_DIR = PROJECT_DIR / "mcp_library"

MCP_REGISTRY_FILE = MCP_LIBRARY_DIR / "installed.json"

MCP_TOOL_CACHE_DIR = MCP_LIBRARY_DIR / "tool_cache"


# ==================================================
# 3. MCP 配置限制
# ==================================================

# 最大 JSON 配置大小：64 KB
MAX_CONFIG_BYTES = 64 * 1024

# 一次最多导入的 MCP 服务数量
MAX_IMPORT_SERVERS = 10

# MCP 服务名称最大长度
MAX_SERVER_NAME_LENGTH = 64

# 单个 MCP 服务允许发现的最大工具数量
MAX_TOOLS_PER_SERVER = 100


# ==================================================
# 4. MCP 连接配置
# ==================================================

MCP_TRANSPORT = "streamable_http"

# 工具发现超时
MCP_DISCOVERY_TIMEOUT = 60.0

# 单次工具调用超时
MCP_CALL_TIMEOUT = 120.0


# ==================================================
# 5. 兼容不同客户端的传输协议命名
# ==================================================

SUPPORTED_TRANSPORT_ALIASES = {
    "http",
    "streamable_http",
    "streamable-http",
}


# ==================================================
# 6. 当前可信远程 MCP 地址
# ==================================================

APPROVED_MCP_ENDPOINTS = {
    "https://docs.langchain.com/mcp",
}

# ==================================================
# 7. MCP 安装与授权配置
# ==================================================

MAX_INSTALLED_SERVERS = 20

# 连接测试结果的有效期：10 分钟
DISCOVERY_TTL = 600

# 最多缓存 32 个待安装的连接测试结果
MAX_PENDING_DISCOVERIES = 32

# 当前经过审核的远程工具
APPROVED_MCP_TOOLS = {
    "https://docs.langchain.com/mcp": {
        "search_docs_by_lang_chain",
        "query_docs_filesystem_docs_by_lang_chain",
    },
}