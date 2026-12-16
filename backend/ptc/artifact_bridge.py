"""AILab PTC Artifact Bridge."""

import logging
import threading
import uuid

from copy import deepcopy
from dataclasses import dataclass, field, replace

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage
from langchain_core.tools import ToolException


logger = logging.getLogger(__name__)


PTC_ARTIFACT_TYPE = "ailab_ptc_artifacts"

SCOPE_KEY = "_ailab_ptc_artifact_scope"

ARTIFACT_TYPES = {
    "search_knowledge": "ailab_knowledge_citations",
    "query_knowledge_agent": "ailab_knowledge_citations",
    "run_workspace_agent": "ailab_generated_files",
}


# ==================================================
# 1. 单次 run_code 的 Artifact 收集器
# ==================================================

@dataclass
class ArtifactScope:

    scope_id: str
    thread_id: str | None
    parent_call_id: str

    entries: list[dict] = field(
        default_factory=list
    )


_SCOPES: dict[str, ArtifactScope] = {}

_LOCK = threading.RLock()


def get_thread_id(runtime):

    info = getattr(
        runtime,
        "execution_info",
        None,
    )

    thread_id = getattr(
        info,
        "thread_id",
        None,
    )

    if not thread_id:

        thread_id = (
            runtime.config
            .get("configurable", {})
            .get("thread_id")
        )

    return str(thread_id) if thread_id else None


# ==================================================
# 2. 获取当前 PTC 调用的真实作用域
# ==================================================

def require_artifact_scope(
    runtime,
    tool_name: str,
):

    if runtime is None:
        return None

    call_id = str(
        runtime.tool_call_id or ""
    )

    scope_id = (
        runtime.config
        .get("configurable", {})
        .get(SCOPE_KEY)
    )

    is_ptc_call = call_id.startswith(
        f"ptc_{tool_name}_"
    )

    # 原生 Tool Calling 保持原有逻辑。
    if not is_ptc_call:

        if scope_id is not None:
            raise ToolException(
                "Unexpected PTC runtime scope."
            )

        return None

    with _LOCK:

        scope = _SCOPES.get(scope_id)

        if scope is None:

            raise ToolException(
                "PTC Artifact Bridge is unavailable."
            )

        if scope.thread_id != get_thread_id(runtime):

            raise ToolException(
                "PTC artifact scope mismatch."
            )

        return scope


# ==================================================
# 3. 保存真实工具返回的 Artifact
# ==================================================

def publish_artifact(
    runtime,
    tool_name: str,
    artifact: dict | None,
):

    scope = require_artifact_scope(
        runtime,
        tool_name,
    )

    if scope is None or artifact is None:
        return

    expected_type = ARTIFACT_TYPES.get(
        tool_name
    )

    if (
        not isinstance(artifact, dict)
        or artifact.get("type") != expected_type
    ):

        raise ToolException(
            "Invalid PTC artifact type."
        )

    if tool_name == "run_workspace_agent":

        if artifact.get("thread_id") != scope.thread_id:

            raise ToolException(
                "Workspace artifact thread mismatch."
            )

    entry = {
        "tool_name": tool_name,
        "tool_call_id": runtime.tool_call_id,
        "artifact": deepcopy(artifact),
    }

    with _LOCK:

        if _SCOPES.get(scope.scope_id) is not scope:

            raise ToolException(
                "PTC artifact scope has expired."
            )

        # 防止同一次内部调用重复登记。
        if any(
            item["tool_call_id"] == runtime.tool_call_id
            for item in scope.entries
        ):

            return

        scope.entries.append(entry)

    logger.info(
        "[PTC Artifact] captured: tool=%s, type=%s",
        tool_name,
        expected_type,
    )


# ==================================================
# 4. 统一读取 Native / PTC Artifact
# ==================================================

def iter_message_artifacts(
    messages,
    tool_name: str,
):

    expected_type = ARTIFACT_TYPES.get(
        tool_name
    )

    for message in messages:

        if not isinstance(message, ToolMessage):
            continue

        artifact = message.artifact

        if not isinstance(artifact, dict):
            continue

        # Native Tool Calling
        if message.name == tool_name:

            if (
                message.status != "error"
                and artifact.get("type") == expected_type
            ):

                yield artifact

            continue

        # Programmatic Tool Calling
        if (
            message.name != "run_code"
            or artifact.get("type") != PTC_ARTIFACT_TYPE
        ):

            continue

        for entry in artifact.get("entries", []):

            if not isinstance(entry, dict):
                continue

            if entry.get("tool_name") != tool_name:
                continue

            payload = entry.get("artifact")

            if (
                isinstance(payload, dict)
                and payload.get("type") == expected_type
            ):

                yield payload


def iter_available_artifacts(
    runtime,
    tool_name: str,
):

    # 以前已经完成的 Graph State 消息。
    yield from iter_message_artifacts(
        runtime.state.get("messages", []),
        tool_name,
    )

    # 本次 run_code 已完成、尚未写入 Graph State
    # 的内部工具结果。
    scope = require_artifact_scope(
        runtime,
        tool_name,
    )

    if scope is None:
        return

    with _LOCK:

        entries = deepcopy(
            scope.entries
        )

    for entry in entries:

        if entry["tool_name"] == tool_name:

            yield entry["artifact"]


# ==================================================
# 5. 在 run_code 外层收集并挂载 Artifact
# ==================================================

class PTCArtifactMiddleware(AgentMiddleware):

    def wrap_tool_call(
        self,
        request,
        handler,
    ):

        if request.tool_call["name"] == "run_code":

            return ToolMessage(
                name="run_code",
                tool_call_id=request.tool_call["id"],
                content=(
                    "PTC requires asynchronous execution."
                ),
                status="error",
            )

        return handler(request)

    async def awrap_tool_call(
        self,
        request,
        handler,
    ):

        if request.tool_call["name"] != "run_code":

            return await handler(request)

        scope = ArtifactScope(
            scope_id=uuid.uuid4().hex,
            thread_id=get_thread_id(request.runtime),
            parent_call_id=request.tool_call["id"],
        )

        # 不修改原始 Graph Config。
        config = dict(
            request.runtime.config
        )

        configurable = dict(
            config.get("configurable", {})
        )

        configurable[SCOPE_KEY] = scope.scope_id

        config["configurable"] = configurable

        scoped_runtime = replace(
            request.runtime,
            config=config,
        )

        scoped_request = replace(
            request,
            runtime=scoped_runtime,
        )

        with _LOCK:

            _SCOPES[scope.scope_id] = scope

        try:

            result = await handler(
                scoped_request
            )

            with _LOCK:

                entries = deepcopy(
                    scope.entries
                )

            if not entries:
                return result

            if not isinstance(result, ToolMessage):

                raise RuntimeError(
                    "Unexpected run_code result type."
                )

            envelope = {
                "type": PTC_ARTIFACT_TYPE,
                "version": 1,
                "thread_id": scope.thread_id,
                "parent_call_id": scope.parent_call_id,
                "entries": entries,
            }

            if result.artifact is not None:

                envelope["interpreter_artifact"] = (
                    result.artifact
                )

            logger.info(
                "[PTC Artifact] attached %d artifacts",
                len(entries),
            )

            return result.model_copy(
                update={
                    "artifact": envelope,
                }
            )

        finally:

            with _LOCK:

                _SCOPES.pop(
                    scope.scope_id,
                    None,
                )