
"""AILab Agent Server entry."""

import argparse
import asyncio
import logging

from functools import lru_cache

from settings import (
    MODEL_PROVIDER,
    create_model,
    create_observability,
)

from agents.main_agent import build_main_agent


logger = logging.getLogger(__name__)


# ==================================================
# 1. Observability
# ==================================================

langfuse, handler = create_observability()


# ==================================================
# 2. Agent Factory
# ==================================================

@lru_cache(maxsize=2)
def get_agent(provider: str):

    if provider not in ("deepseek", "vllm"):
        raise ValueError(
            f"Unsupported model provider: {provider}"
        )

    model = create_model(
        provider=provider
    )

    workspace_enabled = True

    logger.info(
        "[AILab] Building agent: provider=%s, "
        "model=%s, workspace=%s",
        provider,
        model.model_name,
        workspace_enabled,
    )

    return build_main_agent(
        model,
        tool_calling_mode="native",
        enable_workspace=workspace_enabled,
        workspace_provider=provider,
    ).with_config(
        {
            "callbacks": [handler],
            "run_name": f"ailab-{provider}-agent",
            "recursion_limit": 80,
            "metadata": {
                "model_provider": provider,
                "model_name": model.model_name,
            },
        }
    )


# ==================================================
# 3. LangGraph Server exports
# ==================================================

api_agent = get_agent("deepseek")

vllm_agent = get_agent("vllm")


# 兼容之前使用 agent 的测试与 CLI
agent = get_agent(MODEL_PROVIDER)


# ==================================================
# 4. Standalone CLI
# ==================================================

async def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "query",
        nargs="?",
        default="请介绍一下当前平台支持的机器学习模型。",
    )

    parser.add_argument(
        "--provider",
        choices=["deepseek", "vllm"],
        default=MODEL_PROVIDER,
    )

    args = parser.parse_args()

    selected_agent = get_agent(
        args.provider
    )

    try:

        result = await selected_agent.ainvoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": args.query,
                    }
                ]
            }
        )

        for message in result["messages"]:
            message.pretty_print()

    finally:

        langfuse.flush()


if __name__ == "__main__":

    asyncio.run(main())