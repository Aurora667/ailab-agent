"""Sandbox Runtime Configuration."""

SANDBOX_IMAGE = "ailab-sandbox:1.0"

SANDBOX_CPU = "2"

SANDBOX_MEMORY = "2g"

SANDBOX_PIDS_LIMIT = 128

SANDBOX_UID = 10001

SANDBOX_GID = 10001

SANDBOX_LIFETIME_SECONDS = 600

DEFAULT_EXECUTE_TIMEOUT = 60

MAX_EXECUTE_TIMEOUT = 120

MAX_FILE_BYTES = 50 * 1024 * 1024

MAX_EXECUTE_OUTPUT_BYTES = 4 * 1024 * 1024


# 容器内可写的临时目录
SANDBOX_TMPFS = {

    "/workspace": "128m",

    "/context": "128m",

    "/large_tool_results": "128m",

    "/output": "64m",

    "/tmp": "128m",
}


# Backend 文件传输允许访问的目录
WRITABLE_ROOTS = tuple(SANDBOX_TMPFS)

READABLE_ROOTS = (
    "/input",
    "/skills",
    *WRITABLE_ROOTS,
)