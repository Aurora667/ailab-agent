"""Workspace Agent context management.

复用 DeepAgents 原生工具参数截断和工具结果卸载。

不执行：
- 自动历史摘要
- 主动历史摘要
- 上下文超限后的摘要重试
"""

import logging

from deepagents.middleware.filesystem import (
    FilesystemMiddleware,
)

from deepagents.middleware.summarization import (
    SummarizationMiddleware,
)

from .config import MAX_EXECUTE_TIMEOUT


logger = logging.getLogger(__name__)


# ==================================================
# 1. 默认上下文管理配置
# ==================================================

ARGUMENT_TRUNCATION_TRIGGER = 20

ARGUMENT_TRUNCATION_KEEP = 10

MAX_ARGUMENT_LENGTH = 2000

TOOL_EVICTION_TOKEN_LIMIT = 5000


# ==================================================
# 2. 仅执行原生参数截断
# ==================================================

class ArgumentsOnlyMiddleware(
    SummarizationMiddleware
):

    @property
    def name(self) -> str:

        # 使用相同名称，替换 DeepAgents 默认中间件
        return "SummarizationMiddleware"

    def _prepare_request(self, request):

        messages = list(request.messages)

        # 复用框架原生 Token 统计
        total_tokens = self._count_tokens(
            messages,
            request.system_message,
            request.tools,
        )

        # 直接复用框架原生参数截断算法
        truncated_messages, modified = (
            self._truncate_args(
                messages,
                total_tokens,
            )
        )

        if not modified:
            return request

        before_tokens = total_tokens

        after_tokens = self._count_tokens(
            truncated_messages,
            request.system_message,
            request.tools,
        )

        logger.info(
            "[Context] Argument truncation: "
            "messages=%s, estimated_tokens=%s -> %s",
            len(messages),
            before_tokens,
            after_tokens,
        )

        # 只修改本轮模型请求
        # 不替换原始 Graph State 中的消息
        return request.override(
            messages=truncated_messages
        )

    def wrap_model_call(
        self,
        request,
        handler,
    ):

        request = self._prepare_request(
            request
        )

        # 不调用父类的摘要执行逻辑
        return handler(request)

    async def awrap_model_call(
        self,
        request,
        handler,
    ):

        request = self._prepare_request(
            request
        )

        # 不调用父类的摘要执行逻辑
        return await handler(request)


# ==================================================
# 3. 构建 Workspace Agent Middleware
# ==================================================

def build_workspace_context_middleware(
    model,
    backend,
    *,
    truncate_trigger=ARGUMENT_TRUNCATION_TRIGGER,
    truncate_keep=ARGUMENT_TRUNCATION_KEEP,
    max_argument_length=MAX_ARGUMENT_LENGTH,
    tool_token_limit=TOOL_EVICTION_TOKEN_LIMIT,
):

    if not (
        truncate_trigger > truncate_keep > 0
    ):

        raise ValueError(
            "truncate_trigger must be greater "
            "than truncate_keep."
        )

    filesystem = FilesystemMiddleware(

        backend=backend,

        # 原生工具结果卸载
        tool_token_limit_before_evict=(
            tool_token_limit
        ),

        # 不卸载用户消息
        human_message_token_limit_before_evict=None,

        # 不转换二进制消息为 Blob
        offload_binary_content=False,

        # 与 Docker Backend 执行限制一致
        max_execute_timeout=MAX_EXECUTE_TIMEOUT,
    )

    arguments_only = ArgumentsOnlyMiddleware(

        model=model,

        backend=backend,

        # 禁止常规摘要触发
        trigger=None,

        truncate_args_settings={

            "trigger": (
                "messages",
                truncate_trigger,
            ),

            "keep": (
                "messages",
                truncate_keep,
            ),

            "max_length": max_argument_length,

            "truncation_text": (
                "...(argument truncated; "
                "read the file for full content)"
            ),
        },
    )

    return [
        filesystem,
        arguments_only,
    ]