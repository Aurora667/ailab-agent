from langchain.agents import create_agent

from deepagents.middleware.subagents import CompiledSubAgent

from settings import load_prompt

from tools.model_tools import (
    list_models,
    get_model_parameters,
    get_default_parameters,
    get_model_link
)


CONSULT_TOOLS = [
    list_models,
    get_model_parameters,
    get_default_parameters,
    get_model_link
]


def build_consult_agent(model) -> CompiledSubAgent:
    """创建机器学习咨询子 Agent。"""

    agent = create_agent(
        model=model,
        name="consult-agent",
        tools=CONSULT_TOOLS,
        system_prompt=load_prompt("consult.md")
    )

    return {
        "name": "consult-agent",
        "description": (
            "机器学习咨询专家。负责查询平台支持的模型、"
            "解释模型参数、查询默认参数、比较模型原理"
            "以及查询平台工具链接。"
            "适合咨询任务，不负责执行建模训练。"
        ),
        "runnable": agent
    }