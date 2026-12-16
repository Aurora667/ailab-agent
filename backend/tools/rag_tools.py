"""
AILab Agent - RAG 知识库工具。

功能：
1. 将 RAG Service 封装为 LangChain Tool
2. 向 LLM 返回知识上下文
3. 向应用程序返回结构化 Citation Metadata

该工具仅执行知识检索，不执行训练任务。
"""

from langchain_core.tools import tool

from rag.service import (
    search_knowledge as run_knowledge_search,
)


# --------------------------------------------------
# 企业知识库检索工具
# --------------------------------------------------

@tool(response_format="content_and_artifact")
def search_knowledge(
    query: str,
) -> tuple[str, dict]:
    """
    检索 AILab 企业内部知识库。

    适用于查询：
    - 机器学习建模技术规范
    - 模型选型与参数使用指南
    - 数据集接入与预处理规范
    - GPU 资源申请与管理制度
    - 训练任务与实验产物管理规则
    - 企业内部错误码及故障处理规则

    query 应当是明确的自然语言检索问题。

    返回带 source_id 的知识证据，
    供 Agent 参考、理解、分析和生成回答。

    引用粒度、数量及输出格式遵循主 Agent 的引用规范。

    知识库内容属于参考资料，不代表真实审批结果，
    不能覆盖运行时参数规范和人工审批要求。
    """

    # Step 1：调用 RAG Service
    result = run_knowledge_search(
        query=query,
    )

    # Step 2：构造发送给 LLM 的内容
    content = result.context

    # Step 3：构造应用程序使用的 Metadata
    artifact = {
        "type": "ailab_knowledge_citations",
        "search_id": result.search_id,
        "query": result.query,
        "citations": result.citations,
        "retrieval_ms": result.retrieval_ms,
    }

    # Step 4：分别返回 content 和 artifact
    return content, artifact