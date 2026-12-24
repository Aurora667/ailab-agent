"""Durable tool spans and Workspace execution failure feedback."""

import logging
import posixpath
import re
import shlex

from langchain.agents.middleware import AgentMiddleware
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.errors import GraphBubbleUp


logger = logging.getLogger(__name__)
CODE_LIMIT = 64_000
OUTPUT_LIMIT = 16_000
MAX_FAILED_BATCHES = 3
FAILURE_MARKER = "workspace_execution_failed"


def bounded(text, limit):
    return text if len(text) <= limit else text[:limit] + "\n[…内容已截断]"


def text_output(value):
    if isinstance(value, ToolMessage):
        value = value.content
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(
            item if isinstance(item, str) else str(item.get("text", ""))
            for item in value if isinstance(item, str) or isinstance(item, dict) and item.get("type") == "text"
        )
    return ""


def ptc_error(text):
    return bool(re.search(r'^<error type="[^"\n]+">', text, re.M) and text.rstrip().endswith("</error>"))


def attach_trace(config, trace):
    callbacks = config.get("callbacks")
    if callbacks is None or isinstance(callbacks, list):
        config["callbacks"] = [*(callbacks or []), trace]
    else:
        callbacks = callbacks.copy()
        callbacks.add_handler(trace, inherit=True)
        config["callbacks"] = callbacks


class ExecutionTrace(BaseCallbackHandler):
    """Capture the actual tool hierarchy, including QuickJS host calls."""

    def __init__(self, execution, backend=None, *, skip_root=None):
        self.execution = execution
        self.backend = backend
        self.skip_root = skip_root
        self.spans = {}
        self.ptc_by_call = {}
        self.failures = {}
        self.executed = set()

    def _record(self, event_id, kind, payload):
        try:
            self.execution.record_event(event_id, kind, payload)
        except Exception:
            logger.exception("Unable to persist execution event %s", event_id)

    def _python_source(self, command):
        try:
            args = shlex.split(command)
            if len(args) < 2 or args[0] not in {"python", "python3"}:
                return {}
            if args[1] == "-c" and len(args) >= 3:
                return {"python": bounded(args[2], CODE_LIMIT), "source_path": "python -c"}
            if self.backend is None or not args[1].endswith(".py"):
                return {}
            path = posixpath.normpath(posixpath.join("/workspace", args[1]))
            response = self.backend.download_files([path])[0]
            if response.error is None and response.content is not None:
                return {"python": bounded(response.content.decode("utf-8", errors="replace"), CODE_LIMIT), "source_path": path}
        except Exception:
            logger.debug("Python source capture unavailable", exc_info=True)
        return {}

    def on_tool_start(self, serialized, input_str, *, run_id, parent_run_id=None, inputs=None, **kwargs):
        name = (serialized or {}).get("name") or kwargs.get("name") or "tool"
        if name == self.skip_root:
            return
        event_id = str(run_id)
        parent_id = str(parent_run_id) if str(parent_run_id) in self.spans else None
        args = inputs or {}
        safe_args = {key: bounded(value, CODE_LIMIT) for key, value in args.items()
                     if isinstance(value, str) and key in {"code", "command", "file_path", "path", "content", "old_string", "new_string", "query", "question", "task", "pattern"}}
        payload = {"name": name, "parent_event_id": parent_id, "args": safe_args,
                   "tool_call_id": kwargs.get("tool_call_id")}
        if name == "run_code":
            self.ptc_by_call[kwargs.get("tool_call_id")] = event_id
        if name == "execute" and "command" in safe_args:
            payload.update(self._python_source(args["command"]))
        self.spans[event_id] = payload
        self._record(event_id, "start", payload)

    def _ptc_parent(self, event_id):
        while event_id in self.spans:
            span = self.spans[event_id]
            if span["name"] == "run_code":
                return event_id
            event_id = span["parent_event_id"]
        return None

    def on_tool_end(self, output, *, run_id, **kwargs):
        event_id = str(run_id)
        span = self.spans.get(event_id)
        if span is None:
            return
        artifact = getattr(output, "artifact", None)
        exit_code = artifact.get("exit_code") if isinstance(artifact, dict) else None
        text = text_output(output)
        failed = getattr(output, "status", None) == "error" or (exit_code is not None and exit_code != 0)
        if span["name"] == "read_text_file" and isinstance(output, dict):
            failed = failed or bool(output.get("error"))
            text = str(output.get("error") or output.get("text", ""))
        if span["name"] == "run_code":
            failed = failed or bool(self.failures.get(event_id)) or ptc_error(text)
        if span["name"] == "execute":
            ptc_id = self._ptc_parent(event_id)
            if ptc_id:
                self.executed.add(ptc_id)
                command = span["args"].get("command", "")
                if failed:
                    self.failures.setdefault(ptc_id, []).append({"command": command, "output": bounded(text, 4000), "exit_code": exit_code})
                elif exit_code == 0 and ptc_id in self.failures:
                    self.failures[ptc_id] = [item for item in self.failures[ptc_id] if item["command"] != command]
        self._record(event_id, "end", {"status": "error" if failed else "completed", "exit_code": exit_code,
                                       "output": bounded(text, OUTPUT_LIMIT),
                                       "truncated": bool(isinstance(artifact, dict) and artifact.get("truncated"))})

    def on_tool_error(self, error, *, run_id, **kwargs):
        event_id = str(run_id)
        span = self.spans.get(event_id)
        if span is None:
            return
        interrupted = isinstance(error, GraphBubbleUp) or type(error).__name__ == "CancelledError"
        self._record(event_id, "end", {"status": "interrupted" if interrupted else "error", "output": bounded(str(error), OUTPUT_LIMIT)})
        ptc_id = self._ptc_parent(event_id)
        if ptc_id and span["name"] == "execute" and not interrupted:
            self.executed.add(ptc_id)
            self.failures.setdefault(ptc_id, []).append({"command": span["args"].get("command", ""), "output": bounded(str(error), 4000), "exit_code": None})


def consecutive_failures(messages):
    count = 0
    for message in reversed(messages):
        if not isinstance(message, ToolMessage):
            continue
        marker = message.additional_kwargs.get(FAILURE_MARKER)
        if marker is False:
            break
        if marker is True:
            count += 1
    return count


class WorkspaceExecutionMiddleware(AgentMiddleware):
    """Return command failures to the model even when JS ignores tool output."""

    def __init__(self, trace):
        self.trace = trace

    def _feedback(self, request, result):
        if request.tool_call["name"] != "run_code" or not isinstance(result, ToolMessage):
            return result
        result_text = text_output(result)
        if ptc_error(result_text):
            from ptc.registry import get_workspace_ptc_tool_names

            allowed = ", ".join(get_workspace_ptc_tool_names())
            result = result.model_copy(update={"status": "error", "content": (
                result_text + "\nPTC JavaScript 执行失败。检查 const/let 声明、字符串转义、await 以及实际工具 API Reference。"
                f"已注册工具（snake_case 名称映射为 camelCase）：{allowed}。"
                "tools.readTextFile 用于工作区文本，原生 read_file 必须直接调用。"
            )})
        event_id = self.trace.ptc_by_call.get(request.tool_call.get("id"))
        if event_id not in self.trace.executed:
            if consecutive_failures(request.state.get("messages", [])):
                content = text_output(result) + "\n未解决的 Python 错误仍然存在。下一轮 PTC 必须执行修复后的 Python 并验证退出码。"
                if event_id is not None:
                    self.trace._record(event_id, "end", {"status": "error", "output": bounded(content, OUTPUT_LIMIT)})
                return result.model_copy(update={
                    "status": "error",
                    "additional_kwargs": {**result.additional_kwargs, FAILURE_MARKER: True},
                    "content": content,
                })
            return result
        failures = self.trace.failures.get(event_id, [])
        updates = {"additional_kwargs": {**result.additional_kwargs, FAILURE_MARKER: bool(failures)}}
        if failures:
            details = "\n".join(f"{item['command']} (exit {item['exit_code']})\n{item['output']}" for item in failures)
            updates.update(status="error", content=text_output(result) + "\n\nPython execution failed. Inspect the errors, correct the script and run a new PTC with verification.\n" + bounded(details, 8000))
        return result.model_copy(update=updates)

    def wrap_tool_call(self, request, handler):
        return self._feedback(request, handler(request))

    async def awrap_tool_call(self, request, handler):
        return self._feedback(request, await handler(request))

    def before_model(self, state, runtime):
        if consecutive_failures(state.get("messages", [])) >= MAX_FAILED_BATCHES:
            raise RuntimeError("Workspace Python execution failed in three consecutive PTC batches; repair limit reached.")

    async def abefore_model(self, state, runtime):
        return self.before_model(state, runtime)

    def _repair_request(self, request, *, force=False):
        failures = consecutive_failures(request.state.get("messages", []))
        if failures >= MAX_FAILED_BATCHES:
            raise RuntimeError("Workspace Python execution failed in three consecutive PTC batches; repair limit reached.")
        if not failures:
            return request
        guidance = (
            "执行控制反馈：上一轮 Python 已执行且失败，尚未解决。若发生重启，工作文件已恢复到对应断点。"
            "若原任务要求故意注入故障，故障注入阶段已经完成，禁止再次注入。"
            "先根据上面的真实 traceback 和原始任务修正失败原因（例如用 writeFile/editFile 修正脚本），"
            "随后在同一 PTC 中 execute 修复后的 Python 并检查退出码与目标产物。"
            "不要原样重放确定性失败的命令，不要使用当前环境不支持的 shell 命令，也不要仅解释或直接结束。"
            f"当前已失败 {failures} 轮，继续完成原始任务。"
        )
        options = {"messages": [*request.messages, HumanMessage(content=guidance)]}
        if force:
            options["tool_choice"] = "run_code"
        return request.override(**options)

    @staticmethod
    def _has_tool_call(response):
        result = getattr(response, "model_response", response).result
        return any(isinstance(message, AIMessage) and message.tool_calls for message in result)

    def wrap_model_call(self, request, handler):
        repair = self._repair_request(request)
        response = handler(repair)
        if repair is not request and not self._has_tool_call(response):
            return handler(self._repair_request(request, force=True))
        return response

    async def awrap_model_call(self, request, handler):
        repair = self._repair_request(request)
        response = await handler(repair)
        if repair is not request and not self._has_tool_call(response):
            return await handler(self._repair_request(request, force=True))
        return response
