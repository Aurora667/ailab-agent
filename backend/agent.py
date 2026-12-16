"""AILab Agent Server entry."""

import argparse
import asyncio
import logging
import os

from settings import (
    create_model,
    create_observability,
)

from agents.supervisor import build_supervisor


logger = logging.getLogger(__name__)


# ============================================================
# 1. Initialize shared model
# ============================================================

model = create_model()


# ============================================================
# 2. Initialize observability
# ============================================================

langfuse, handler = create_observability()


# ============================================================
# 3. Enable PTC artifact support
# ============================================================

os.environ["AILAB_TOOL_CALLING_MODE"] = "ptc"

os.environ["AILAB_PTC_ARTIFACTS"] = "1"


# ============================================================
# 4. Build static PTC Supervisor
# ============================================================

logger.info(
    "[AILab] Building PTC Supervisor"
)

agent = build_supervisor(
    model,
    tool_calling_mode="ptc",
).with_config(
    {
        "callbacks": [handler],
        "run_name": "ailab-web-agent",
        "recursion_limit": 80,
    }
)


# ============================================================
# 5. Standalone CLI test
# ============================================================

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