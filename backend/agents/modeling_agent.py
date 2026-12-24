"""AILab specialized Modeling Agent.

Responsibilities:
- Model consultation
- Model parameter queries
- Dataset preparation
- Configuration validation
- HITL-protected training
"""

import logging

from langchain.agents import create_agent

from langchain.agents.middleware import (
    AgentMiddleware,
    HumanInTheLoopMiddleware,
)

from deepagents.middleware.subagents import (
    CompiledSubAgent,
)

from langchain_quickjs import (
    CodeInterpreterMiddleware,
)

from settings import load_prompt
from services.task_lifecycle import (
    LocalGraphFlushMiddleware,
    TaskLifecycleMiddleware,
)

from tools.data_tools import (
    inspect_dataset,
    preprocess_data,
)

from tools.training_tools import train_model

from ptc.registry import (
    get_ptc_tools,
    get_ptc_tool_names,
)

from ptc.config import (
    PTC_TOOL_NAME,
    PTC_MODE,
    PTC_TIMEOUT_SECONDS,
    PTC_MEMORY_LIMIT,
    PTC_MAX_CALLS,
    PTC_MAX_RESULT_CHARS,
)


logger = logging.getLogger(__name__)


# ==================================================
# 1. Native-only tools
# ==================================================

MODELING_NATIVE_TOOLS = (
    inspect_dataset,
    preprocess_data,
    train_model,
)


# ==================================================
# 2. Model-facing tool visibility
# ==================================================

class ModelingPTCVisibilityMiddleware(AgentMiddleware):

    def filter_request(self, request):

        allowed_names = {
            PTC_TOOL_NAME,
            *(
                tool.name
                for tool in MODELING_NATIVE_TOOLS
            ),
        }

        def get_name(tool):

            if isinstance(tool, dict):
                return tool.get("name")

            return getattr(tool, "name", None)

        visible_tools = [
            tool
            for tool in request.tools
            if get_name(tool) in allowed_names
        ]

        visible_names = {
            get_name(tool)
            for tool in visible_tools
        }

        if not allowed_names.issubset(visible_names):

            raise RuntimeError(
                "Modeling Agent is missing required tools: "
                f"{allowed_names - visible_names}"
            )

        logger.info(
            "[Modeling PTC] Visible tools: %s",
            sorted(visible_names),
        )

        return request.override(
            tools=visible_tools
        )

    def wrap_model_call(self, request, handler):

        return handler(
            self.filter_request(request)
        )

    async def awrap_model_call(
        self,
        request,
        handler,
    ):

        return await handler(
            self.filter_request(request)
        )


# ==================================================
# 3. Modeling PTC middleware
# ==================================================

def build_modeling_ptc_middleware():

    allowed_tools = get_ptc_tool_names()

    native_only_names = {
        tool.name
        for tool in MODELING_NATIVE_TOOLS
    }

    if native_only_names.intersection(allowed_tools):

        raise RuntimeError(
            "Native-only modeling tools must not "
            "be exposed through PTC."
        )

    logger.info(
        "[Modeling PTC] Registered tools: %s",
        allowed_tools,
    )

    return CodeInterpreterMiddleware(
        tool_name=PTC_TOOL_NAME,
        ptc=allowed_tools,
        subagents=False,
        mode=PTC_MODE,
        timeout=PTC_TIMEOUT_SECONDS,
        memory_limit=PTC_MEMORY_LIMIT,
        max_ptc_calls=PTC_MAX_CALLS,
        max_result_chars=PTC_MAX_RESULT_CHARS,
    )


# ==================================================
# 4. Build specialized Modeling Agent
# ==================================================

def build_modeling_agent(model) -> CompiledSubAgent:

    modeling_tools = [
        *get_ptc_tools(),
        *MODELING_NATIVE_TOOLS,
    ]

    system_prompt = load_prompt(
        "modeling.md"
    )

    middleware = [

        HumanInTheLoopMiddleware(
            interrupt_on={
                "train_model": {
                    "allowed_decisions": [
                        "approve",
                        "reject",
                    ],
                },
            },
        ),

        TaskLifecycleMiddleware(["train_model"]),
        LocalGraphFlushMiddleware("task"),
        build_modeling_ptc_middleware(),

        ModelingPTCVisibilityMiddleware(),

    ]

    agent = create_agent(
        model=model,
        name="modeling-agent",
        system_prompt=system_prompt,
        tools=modeling_tools,
        middleware=middleware,
    )

    return {
        "name": "modeling-agent",

        "description": (
            "机器学习咨询与建模专家。"
            "负责查询平台支持的模型、参数规范、"
            "默认参数及模型链接，"
            "比较模型、制定建模方案、"
            "模拟数据集检查与预处理、"
            "参数合法性校验及人工审批保护下的模拟训练。"
            "传入完整任务、用户约束及必要上下文。"
            "不负责企业知识库检索或真实文件处理。"
        ),

        "runnable": agent,
    }
