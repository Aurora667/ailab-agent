"""Track selected tool invocations without adding their state to model context."""

import asyncio
from contextlib import contextmanager
import json
import logging
import os

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage
from langgraph.errors import GraphBubbleUp, GraphInterrupt, NodeCancelledError
from langgraph.types import Command

from services.task_runs import active_task, get_active_task, task_journal


logger = logging.getLogger(__name__)


def _flush_local_graph_state():
    """Commit the local dev server's pending graph and run state before delegation.

    LangGraph dev stores checkpoints in memory and normally flushes them every
    ten seconds. An abrupt process exit within that window can lose the thread
    that owns an otherwise durable workspace checkpoint. Production runtimes
    use their own configured persistence and need no such compatibility hook.
    """
    if os.getenv("LANGSMITH_LANGGRAPH_API_VARIANT") != "local_dev":
        return
    if os.getenv("LANGGRAPH_DISABLE_FILE_PERSISTENCE", "false").lower() == "true":
        return
    try:
        from langgraph_runtime_inmem._persistence import _flush_once
    except ImportError:
        logger.warning("Local LangGraph runtime does not expose a persistence flush")
        return
    _flush_once()


def _result_status(result):
    messages = result.update.get("messages", []) if isinstance(result, Command) and isinstance(result.update, dict) else [result]
    for message in messages:
        if isinstance(message, ToolMessage):
            if message.status == "error":
                return "failed"
            if isinstance(message.content, str):
                try:
                    content = json.loads(message.content)
                except ValueError:
                    continue
                if isinstance(content, dict) and content.get("status") in {"error", "failed", "validation_failed"}:
                    return "failed"
    return "succeeded"


class TaskLifecycleMiddleware(AgentMiddleware):
    def __init__(self, tool_names, journal=None):
        self.tool_names = frozenset(tool_names)
        self.journal = journal or task_journal

    def _claim(self, request):
        call = request.tool_call
        if call["name"] not in self.tool_names or not call.get("id"):
            return None
        info = getattr(request.runtime, "execution_info", None)
        config = request.runtime.config or {}
        configurable = config.get("configurable") or {}
        thread_id = getattr(info, "thread_id", None) or configurable.get("thread_id")
        if not thread_id:
            return None
        run_id = getattr(info, "run_id", None) or (config.get("metadata") or {}).get("run_id")
        provider = (config.get("metadata") or {}).get("model_provider")
        execution_plan = configurable.get("workspace_execution_plan", "docker") if call["name"] == "run_workspace_agent" else None
        # With synchronous graph durability, the checkpoint preceding this tool
        # is already available to the dev runtime when the tool is admitted.
        _flush_local_graph_state()
        return self.journal.claim(str(thread_id), call["id"], call["name"], call["args"], str(run_id) if run_id else None, provider, execution_plan)

    @contextmanager
    def _executing(self, execution):
        token = active_task.set(execution)
        try:
            with execution.keep_alive():
                try:
                    yield
                except GraphInterrupt:
                    execution.finish("waiting_approval")
                    raise
                except (GraphBubbleUp, asyncio.CancelledError, NodeCancelledError):
                    execution.finish("interrupted")
                    raise
                except Exception:
                    execution.finish("failed")
                    raise
        finally:
            active_task.reset(token)

    def wrap_tool_call(self, request, handler):
        execution = self._claim(request)
        if execution is None:
            return handler(request)
        if execution.replay:
            return execution.result
        if execution.tool_name == "task":
            from services.execution_trace import ExecutionTrace, attach_trace

            attach_trace(request.runtime.config, ExecutionTrace(execution, skip_root="task"))
        with self._executing(execution):
            result = handler(request)
            execution.finish(_result_status(result), result)
            return result

    async def awrap_tool_call(self, request, handler):
        execution = await asyncio.to_thread(self._claim, request)
        if execution is None:
            return await handler(request)
        if execution.replay:
            return execution.result
        if execution.tool_name == "task":
            from services.execution_trace import ExecutionTrace, attach_trace

            attach_trace(request.runtime.config, ExecutionTrace(execution, skip_root="task"))
        with self._executing(execution):
            result = await handler(request)
            await asyncio.to_thread(execution.finish, _result_status(result), result)
            return result


class LocalGraphFlushMiddleware(AgentMiddleware):
    """Flush local dev graph checkpoints before model/tool calls and track step progress."""

    def __init__(self, tool_name: str | None = None):
        self.tool_name = tool_name

    def before_model(self, state, runtime):
        if self.tool_name:
            execution = get_active_task(self.tool_name)
            messages = state.get("messages", [])
            if execution is not None and messages and isinstance(messages[-1], ToolMessage):
                execution.record_checkpoint_step()
        return None

    async def abefore_model(self, state, runtime):
        return await asyncio.to_thread(self.before_model, state, runtime)

    def wrap_model_call(self, request, handler):
        _flush_local_graph_state()
        return handler(request)

    async def awrap_model_call(self, request, handler):
        await asyncio.to_thread(_flush_local_graph_state)
        return await handler(request)

    def wrap_tool_call(self, request, handler):
        _flush_local_graph_state()
        return handler(request)

    async def awrap_tool_call(self, request, handler):
        await asyncio.to_thread(_flush_local_graph_state)
        return await handler(request)


class MessageCheckpointMiddleware(AgentMiddleware):
    """Legacy SQLite message checkpointer kept for backward compatibility."""

    def __init__(self, tool_name):
        self.tool_name = tool_name

    def before_model(self, state, runtime):
        execution = get_active_task(self.tool_name)
        messages = state.get("messages", [])
        if execution is not None and messages and isinstance(messages[-1], ToolMessage):
            execution.save_checkpoint({"messages": messages})
        return None

    async def abefore_model(self, state, runtime):
        return await asyncio.to_thread(self.before_model, state, runtime)
