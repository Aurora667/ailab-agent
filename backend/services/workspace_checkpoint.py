"""Persist a completed Workspace tool batch and the files it produced."""

import asyncio
import logging
from typing import NotRequired

from langchain.agents.middleware import AgentMiddleware, AgentState
from langchain_core.messages import HumanMessage, ToolMessage

from file_manager.storage import MAX_FILE_BYTES, MAX_TASK_BYTES, validate_virtual_path
from sandbox_manager.function_05_artifact_exporter import discover_files
from services.multimodal_projection import ATTACHMENT_KEY
from services.task_lifecycle import _flush_local_graph_state


logger = logging.getLogger(__name__)


class WorkspaceSnapshotState(AgentState):
    workspace_snapshot_id: NotRequired[str]
    workspace_snapshot_tool: NotRequired[str | None]


def last_tool_result(messages):
    return next((message.id or message.tool_call_id for message in reversed(messages) if isinstance(message, ToolMessage)), None)


def capture_workspace_files(backend):
    files = []
    size = 0
    seen = set()
    for item in discover_files(backend, allow_empty=True):
        path = validate_virtual_path(item["path"])
        expected_size = item["size_bytes"]
        if path in seen or type(expected_size) is not int or not 0 <= expected_size <= MAX_FILE_BYTES:
            raise ValueError("Invalid workspace snapshot inventory")
        seen.add(path)
        response = backend.download_files([path])[0]
        if response.error or response.content is None or len(response.content) != expected_size:
            raise RuntimeError("Unable to snapshot workspace file")
        size += expected_size
        if size > MAX_TASK_BYTES:
            raise ValueError("Workspace checkpoint exceeds storage quota")
        files.append((path, response.content))
    return files


class WorkspaceCheckpointMiddleware(AgentMiddleware):
    state_schema = WorkspaceSnapshotState

    def __init__(self, backend, execution, *, native=False):
        self.backend = backend
        self.execution = execution
        self.native = native

    def before_model(self, state, runtime):
        messages = state.get("messages", [])
        # A before-model hook runs after the entire preceding tool batch.
        if self.native:
            marker = last_tool_result(messages)
            if marker is None or (state.get("workspace_snapshot_id") and state.get("workspace_snapshot_tool") == marker):
                return None
            # Storage must succeed before the matching reference becomes part
            # of the graph state. A failure leaves the older boundary usable.
            snapshot_id = self.execution.save_workspace_snapshot(capture_workspace_files(self.backend))
            return {"workspace_snapshot_id": snapshot_id, "workspace_snapshot_tool": marker}
        if not messages or not isinstance(messages[-1], ToolMessage):
            return None
        try:
            self.execution.save_checkpoint({"messages": messages, "files": capture_workspace_files(self.backend)})
        except Exception:
            # Preserve the previous complete checkpoint if the new snapshot fails.
            logger.exception("Unable to save Workspace checkpoint")
        return None

    async def abefore_model(self, state, runtime):
        return await asyncio.to_thread(self.before_model, state, runtime)

    def wrap_model_call(self, request, handler):
        if self.native:
            _flush_local_graph_state()
        return handler(request)

    async def awrap_model_call(self, request, handler):
        if self.native:
            await asyncio.to_thread(_flush_local_graph_state)
        return await handler(request)

    def wrap_tool_call(self, request, handler):
        if self.native:
            _flush_local_graph_state()
        return handler(request)

    async def awrap_tool_call(self, request, handler):
        if self.native:
            await asyncio.to_thread(_flush_local_graph_state)
        return await handler(request)


async def find_workspace_checkpoint(agent, config, execution):
    """Find the newest native state whose completed tool results have a file snapshot.

    A crash between tools and the snapshot hook can leave a newer graph checkpoint
    whose file state was not committed. Replay the preceding compatible state.
    """
    found_snapshot = False
    async for state in agent.aget_state_history(config):
        snapshot_id = state.values.get("workspace_snapshot_id")
        if not snapshot_id:
            continue
        found_snapshot = True
        if state.values.get("workspace_snapshot_tool") != last_tool_result(state.values.get("messages", [])):
            continue
        try:
            files = await asyncio.to_thread(execution.load_workspace_snapshot, snapshot_id)
        except FileNotFoundError:
            continue
        return state, files
    if found_snapshot:
        raise RuntimeError("No recoverable graph checkpoint has a matching Workspace snapshot")
    return None


def restore_workspace_files(backend, files):
    files = [(validate_virtual_path(path), data) for path, data in files]
    if files:
        responses = backend.upload_files(files)
        if len(responses) != len(files):
            raise RuntimeError("Incomplete Workspace checkpoint restore")
        for (path, data), response in zip(files, responses, strict=True):
            if response.error or response.path != path:
                raise RuntimeError(f"Workspace checkpoint restore failed: {path}")
            downloaded = backend.download_files([path])[0]
            if downloaded.error or downloaded.content != data:
                raise RuntimeError(f"Workspace checkpoint verification failed: {path}")

def refresh_workspace_messages(messages, source_message):
    messages = list(messages)
    if not messages or not isinstance(messages[0], HumanMessage):
        raise RuntimeError("Invalid Workspace checkpoint message history")
    # Rebuild the original source message, including fresh remote image IDs.
    messages[0] = source_message.model_copy(update={"id": messages[0].id})
    for index, message in enumerate(messages[1:], start=1):
        if isinstance(message, ToolMessage) and isinstance(message.artifact, dict) and ATTACHMENT_KEY in message.artifact:
            artifact = dict(message.artifact)
            artifact.pop(ATTACHMENT_KEY)
            # Image registry references belong to the old Sandbox. The underlying
            # file is restored and can be read again with the new registry.
            messages[index] = message.model_copy(update={
                "artifact": artifact or None,
                "content": str(message.content) + " The historical image attachment expired; read its restored file again if needed.",
            })
    return messages


def restore_workspace_checkpoint(backend, checkpoint, source_message):
    """Compatibility with tasks whose old checkpoints include message history."""
    restore_workspace_files(backend, checkpoint["files"])
    return refresh_workspace_messages(checkpoint["messages"], source_message)


class WorkspaceRecoveryProjectionMiddleware(AgentMiddleware):
    """Refresh transient attachments in model requests without changing native state."""

    def __init__(self, replacements):
        self.replacements = replacements

    def _request(self, request):
        if not self.replacements:
            return request
        return request.override(messages=[
            self.replacements.get(message.id, message) for message in request.messages
        ])

    def wrap_model_call(self, request, handler):
        return handler(self._request(request))

    async def awrap_model_call(self, request, handler):
        return await handler(self._request(request))
