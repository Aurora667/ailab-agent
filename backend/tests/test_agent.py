import argparse

from settings import (
    create_model,
    create_observability
)

from agents.consult_agent import build_consult_agent

from agents.modeling_agent import build_modeling_agent


def run_test(agent_name: str, query: str):

    model = create_model()

    langfuse, handler = create_observability()

    if agent_name == "consult":

        subagent = build_consult_agent(model)

    else:

        subagent = build_modeling_agent(model)

    agent = subagent["runnable"]

    print("=" * 60)
    print(f"Agent: {subagent['name']}")
    print(f"User: {query}")
    print("=" * 60)

    try:

        result = agent.invoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": query
                    }
                ]
            },
            config={
                "callbacks": [handler],
                "run_name": f"ailab-{agent_name}-test",
                "recursion_limit": 40
            }
        )

        for message in result["messages"]:

            message.pretty_print()

    finally:

        langfuse.flush()


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "agent_name",
        choices=["consult", "modeling"]
    )

    parser.add_argument("query")

    args = parser.parse_args()

    run_test(
        args.agent_name,
        args.query
    )