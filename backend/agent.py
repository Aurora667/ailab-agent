"""AILab Agent Server entry."""

import argparse
import asyncio
import logging

from settings import (
    create_model,
    create_observability,
)

from agents.main_agent import build_main_agent


logger = logging.getLogger(__name__)


# ==================================================
# 1. Shared model
# ==================================================

model = create_model()


# ==================================================
# 2. Observability
# ==================================================

langfuse, handler = create_observability()


# ==================================================
# 3. Native Main + Specialized Agents
# ==================================================

logger.info(
    "[AILab] Building Native Main Agent "
    "with specialized agents"
)

agent = build_main_agent(
    model,
    tool_calling_mode="native",
).with_config(
    {
        "callbacks": [handler],
        "run_name": "ailab-web-agent",
        "recursion_limit": 80,
    }
)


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

    args = parser.parse_args()

    try:

        result = await agent.ainvoke(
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