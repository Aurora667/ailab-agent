"""AILab Knowledge Agent.

独立完成企业知识库查询与证据整理。

通过 Agent-as-Tool 模式向 Supervisor 返回：
1. 精简的知识结论与选定证据。
2. 真实 Citation Artifact。

不修改原有 RAG Pipeline。
"""
from langchain.tools import ToolRuntime

from ptc.artifact_bridge import (
    SCOPE_KEY,
    PTCArtifactMiddleware,
    require_artifact_scope,
    publish_artifact,
    iter_message_artifacts,
)
import asyncio
import contextvars
import json
import re
from langchain_quickjs import (
    CodeInterpreterMiddleware,
)

from ptc.config import (
    PTC_TOOL_NAME,
    PTC_MODE,
    PTC_TIMEOUT_SECONDS,
    PTC_MEMORY_LIMIT,
)

from ptc.tool_visibility import (
    PTCOnlyVisibilityMiddleware,
)
from copy import deepcopy

from langchain.agents import create_agent

from langchain.tools import tool

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    ToolMessage,
)

from langchain_core.runnables import RunnableConfig

from settings import load_prompt
from services.task_lifecycle import (
    LocalGraphFlushMiddleware,
    _flush_local_graph_state,
)
from services.task_runs import active_task, get_active_task

from tools.rag_tools import search_knowledge


# ==================================================
# 1. 引用协议
# ==================================================

CITATION_ARTIFACT_TYPE = (
    "ailab_knowledge_citations"
)

CITATION_ID_PATTERN = re.compile(
    r"^S[0-9a-f]{12}_[1-9]\d*$"
)

CITATION_GROUP_PATTERN = re.compile(
    r"\[\[([^\[\]\r\n]+)\]\]"
)


# ==================================================
# 2. 构建独立 Knowledge Agent
# ==================================================
def build_knowledge_ptc_middleware():

    return CodeInterpreterMiddleware(
        tool_name=PTC_TOOL_NAME,

        ptc=[
            search_knowledge.name,
        ],

        subagents=False,

        mode=PTC_MODE,

        timeout=PTC_TIMEOUT_SECONDS,

        memory_limit=PTC_MEMORY_LIMIT,

        max_ptc_calls=8,

        max_result_chars=24000,
    )


def build_knowledge_agent(model):

    middleware = [
        LocalGraphFlushMiddleware("query_knowledge_agent"),

        # Capture trusted retrieval artifacts.
        PTCArtifactMiddleware(),

        # Generate PTC API Reference and execute JS.
        build_knowledge_ptc_middleware(),

        # Hide native retrieval schema from the LLM.
        PTCOnlyVisibilityMiddleware(
            tool_name=PTC_TOOL_NAME,
        ),

    ]

    agent = create_agent(

        model=model,

        name="knowledge-agent",

        system_prompt=load_prompt(
            "knowledge.md"
        ),

        tools=[
            search_knowledge,
        ],

        middleware=middleware,

        checkpointer=False,

    )

    return agent
# ==================================================
# 3. 提取真实检索证据
# ==================================================
def collect_citations(
    messages: list,
) -> dict:

    citations = {}

    conflicts = set()

    search_ids = []

    retrieval_ms = 0.0

    # Only trust successful tool messages.
    successful_messages = [

        message

        for message in messages

        if isinstance(message, ToolMessage)

        and message.status == "success"

    ]

    # Supports both native and PTC artifacts.
    artifacts = iter_message_artifacts(
        successful_messages,
        "search_knowledge",
    )

    for artifact in artifacts:

        evidence_map = artifact.get(
            "citations",
            {},
        )

        if not isinstance(evidence_map, dict):
            continue

        search_id = artifact.get("search_id")

        # Avoid counting the same retrieval twice.
        is_new_search = True

        if isinstance(search_id, str):

            if search_id in search_ids:

                is_new_search = False

            else:

                search_ids.append(search_id)

        elapsed = artifact.get(
            "retrieval_ms",
            0,
        )

        if (
            is_new_search
            and isinstance(elapsed, (int, float))
        ):

            retrieval_ms += elapsed

        # Validate and merge trusted evidence.
        for citation_id, evidence in evidence_map.items():

            if not isinstance(citation_id, str):
                continue

            if not CITATION_ID_PATTERN.fullmatch(
                citation_id
            ):
                continue

            if not isinstance(evidence, dict):
                continue

            if evidence.get(
                "citation_id"
            ) != citation_id:
                continue

            if citation_id in conflicts:
                continue

            previous = citations.get(citation_id)

            # Reject conflicting citation IDs.
            if previous is not None:

                if previous != evidence:

                    citations.pop(
                        citation_id,
                        None,
                    )

                    conflicts.add(citation_id)

                    continue

            citations[citation_id] = deepcopy(
                evidence
            )

    return {

        "citations": citations,

        "search_ids": search_ids,

        "retrieval_ms": round(
            retrieval_ms,
            2,
        ),

    }

# ==================================================
# 4. 提取子 Agent 最终知识结论
# ==================================================

def extract_final_answer(
    messages: list,
) -> str:

    if not messages:
        return ""

    message = messages[-1]

    # 必须是真正完成的 AIMessage
    if not isinstance(message, AIMessage):
        return ""

    if message.tool_calls:
        return ""

    content = message.content

    if isinstance(content, str):
        return content.strip()

    if isinstance(content, list):

        return "\n".join(

            block["text"]

            for block in content

            if isinstance(block, dict)

            and block.get("type") == "text"

            and isinstance(
                block.get("text"),
                str,
            )

        ).strip()

    return ""


# ==================================================
# 5. 提取并验证引用编号
# ==================================================

def extract_citation_ids(
    answer: str,
) -> list[str]:

    result = []

    for match in (
        CITATION_GROUP_PATTERN.finditer(answer)
    ):

        for citation_id in match.group(1).split(","):

            citation_id = citation_id.strip()

            if not CITATION_ID_PATTERN.fullmatch(
                citation_id
            ):

                raise ValueError(
                    "Invalid citation ID format."
                )

            if citation_id not in result:
                result.append(citation_id)

    return result


# ==================================================
# 6. Citation Bridge
# ==================================================

def build_knowledge_result(
    question: str,
    messages: list,
) -> tuple[str, dict]:

    # 从真实工具消息中提取引用
    collected = collect_citations(messages)

    all_citations = collected["citations"]

    # 提取子 Agent 的最终回答
    answer = extract_final_answer(messages)

    # 父 Agent 接收的 Artifact
    artifact = {

        "type": CITATION_ARTIFACT_TYPE,

        "query": question,

        "search_ids": collected["search_ids"],

        "retrieval_ms": collected["retrieval_ms"],

        "citations": {},

    }

    # 单次检索时兼容原有 search_id 字段
    if len(collected["search_ids"]) == 1:

        artifact["search_id"] = (
            collected["search_ids"][0]
        )

    if not answer:

        return (
            "知识库子 Agent 未能生成完整的查询结果。",
            artifact,
        )

    try:

        selected_ids = extract_citation_ids(
            answer
        )

    except ValueError:

        return (
            "知识库子 Agent 返回了无效引用编号，"
            "当前结果不能作为已验证的企业知识依据。",
            artifact,
        )

    # 没有真实引用，不向 Supervisor 提供
    # 无依据的企业知识结论
    if not selected_ids:

        return (
            "本次知识查询未形成带有效引用的结论。"
            "请勿将其视为已验证的企业知识。",
            artifact,
        )

    # 校验引用确实来自本次真实检索
    if any(

        citation_id not in all_citations

        for citation_id in selected_ids

    ):

        return (
            "知识库子 Agent 的部分引用无法匹配真实证据，"
            "当前结论未通过引用真实性校验。",
            artifact,
        )

    # 只转发子 Agent 实际采用的真实证据
    selected_citations = {

        citation_id: all_citations[citation_id]

        for citation_id in selected_ids

    }

    artifact["citations"] = selected_citations

    # 给 Supervisor 提供必要的原文证据
    # 避免只有子 Agent 的总结，无法核对原文
    evidence_context = [

        {

            "source_id": citation_id,

            "document": evidence.get("title", ""),

            "section": evidence.get("section", ""),

            "content": evidence.get("quote", ""),
            "content_type": evidence.get("content_type", "text"),
            "has_image": bool(evidence.get("asset_path")),

        }

        for citation_id, evidence
        in selected_citations.items()

    ]

    content = json.dumps(

        {

            "agent": "knowledge-agent",

            "question": question,

            "conclusion": answer,

            "evidence": evidence_context,

        },

        ensure_ascii=False,

    )

    return content, artifact


# ==================================================
# 7. 封装为 Supervisor 可调用的工具
# ==================================================

def build_knowledge_agent_tool(model):

    knowledge_agent = build_knowledge_agent(
        model
    )

    @tool(
        "query_knowledge_agent",
        response_format="content_and_artifact",
    )
    async def query_knowledge_agent(
        question: str,
        config: RunnableConfig,
        runtime: ToolRuntime = None,
    ) -> tuple[str, dict]:
        """查询 AILab 企业内部知识库。

        适用于企业内部技术规范、建模制度、
        数据预处理要求、GPU 资源管理、
        实验产物管理及知识库文档查询，也包括已入库 PDF 论文、图表和图注。

        输入完整的知识查询任务及相关上下文。
        返回知识结论和真实引用证据。

        不负责查询平台实时支持的模型参数，
        不执行建模或训练任务。
        """

        require_artifact_scope(
            runtime,
            "query_knowledge_agent",
        )

        child_config = dict(config)

        configurable = dict(
            child_config.get("configurable", {})
        )

        configurable.pop(
            SCOPE_KEY,
            None,
        )

        child_config["configurable"] = configurable

        execution = get_active_task("query_knowledge_agent")
        if execution is not None:
            from services.execution_trace import ExecutionTrace, attach_trace

            attach_trace(child_config, ExecutionTrace(execution))
        graph_checkpointer = (
            (runtime.config.get("configurable") or {}).get("__pregel_checkpointer")
            if runtime is not None
            else configurable.get("__pregel_checkpointer")
        )

        if execution is not None and graph_checkpointer is not None:
            child_thread_id = await asyncio.to_thread(
                execution.bind_child_graph,
                "knowledge",
            )
            child_agent = knowledge_agent.copy(
                update={"checkpointer": graph_checkpointer}
            )
            native_config = {
                "configurable": {"thread_id": child_thread_id},
                "tags": [*config.get("tags", []), "knowledge-agent"],
            }
            if child_config.get("callbacks") is not None:
                native_config["callbacks"] = child_config["callbacks"]
            if config.get("recursion_limit") is not None:
                native_config["recursion_limit"] = config["recursion_limit"]

            async def _run_native_knowledge():
                token = active_task.set(execution)
                try:
                    state = await child_agent.aget_state(native_config)
                    if state is not None and state.values and state.values.get("messages"):
                        if not state.next:
                            return state.values
                        resume_config = {
                            **native_config,
                            "configurable": state.config["configurable"],
                        }
                        out = await child_agent.ainvoke(
                            None,
                            config=resume_config,
                            durability="sync",
                        )
                    else:
                        legacy_checkpoint = await asyncio.to_thread(
                            execution.load_checkpoint
                        )
                        initial_messages = (
                            legacy_checkpoint["messages"]
                            if legacy_checkpoint
                            else [HumanMessage(content=question)]
                        )
                        out = await child_agent.ainvoke(
                            {"messages": initial_messages},
                            config=native_config,
                            durability="sync",
                        )
                    await asyncio.to_thread(_flush_local_graph_state)
                    return out
                finally:
                    active_task.reset(token)

            result = await asyncio.create_task(
                _run_native_knowledge(),
                context=contextvars.Context(),
            )
        else:
            checkpoint = execution.load_checkpoint() if execution is not None else None
            messages = checkpoint["messages"] if checkpoint else [HumanMessage(content=question)]

            result = await knowledge_agent.ainvoke(
                {
                    "messages": messages,
                },
                config=child_config,
            )

        content, artifact = build_knowledge_result(
            question=question,
            messages=result["messages"],
        )

        # 保存已经经过原有 Citation Bridge
        # 真实性校验的引用证据。
        publish_artifact(
            runtime=runtime,
            tool_name="query_knowledge_agent",
            artifact=artifact,
        )

        return content, artifact

    return query_knowledge_agent
