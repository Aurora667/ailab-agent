from langchain.agents import create_agent

from deepagents.middleware.subagents import CompiledSubAgent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from settings import load_prompt

from tools.model_tools import (
    list_models,
    get_model_parameters,
    get_default_parameters
)

from tools.data_tools import (
    inspect_dataset,
    preprocess_data
)

from tools.validation_tools import validate_config

from tools.training_tools import train_model


MODELING_TOOLS = [
    list_models,
    get_model_parameters,
    get_default_parameters,
    inspect_dataset,
    preprocess_data,
    validate_config,
    train_model
]


def build_modeling_agent(model) -> CompiledSubAgent:
    """创建机器学习建模子 Agent。"""

    agent = create_agent(
        model=model,
        name="modeling-agent",
        tools=MODELING_TOOLS,
        system_prompt=load_prompt("modeling.md"),

        middleware=[
            HumanInTheLoopMiddleware(
                interrupt_on={
                    "train_model": {
                        "allowed_decisions": [
                            "approve",
                            "reject"
                        ]
                    }
                }
            )
        ]
    )

    return {
        "name": "modeling-agent",
        "description": (
            "机器学习建模专家。负责理解建模需求、"
            "选择模型、检查数据集、执行模拟数据预处理、"
            "配置并校验模型参数、提交模拟训练任务，"
            "以及汇总多个模型的建模结果。"
            "适合建模、训练、数据处理和参数配置检查任务。"
        ),
        "runnable": agent
    }