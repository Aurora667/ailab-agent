"""
AILab RAG - 引用证据管理。

功能：
1. 为检索结果分配 Citation ID
2. 构造结构化证据
3. 生成原始文档下载地址
4. 构造供 LLM 使用的知识上下文

不调用 LLM，不执行数据库检索。
"""

import json

from urllib.parse import quote

from .schemas import RetrievedChunk


# --------------------------------------------------
# 1. 构造原始文档下载路径
# --------------------------------------------------

def build_download_path(doc_id: str) -> str:
    """根据文档 ID 生成相对 HTTP 下载路径。"""

    encoded_doc_id = quote(doc_id, safe="")

    return (
        f"/knowledge/documents/"
        f"{encoded_doc_id}/download"
    )


# --------------------------------------------------
# 2. 构造结构化引用证据
# --------------------------------------------------


def build_citations(
    results: list[RetrievedChunk],
) -> dict[str, dict]:
    """将多阶段检索结果转换为 Citation 字典。"""

    citations = {}

    seen_chunk_ids = set()

    for result in results:

        chunk = result.chunk

        # 防止同一个 Chunk 被重复加入
        if chunk.chunk_id in seen_chunk_ids:
            continue

        seen_chunk_ids.add(chunk.chunk_id)

        # 为当前检索结果分配证据编号
        citation_id = f"S{len(citations) + 1}"

        citations[citation_id] = {

            # ==========================================
            # 1. 证据标识
            # ==========================================

            "citation_id": citation_id,

            "chunk_id": chunk.chunk_id,
            "doc_id": chunk.doc_id,

            # ==========================================
            # 2. 文档信息
            # ==========================================

            "title": chunk.title,
            "version": chunk.version,
            "file_name": chunk.file_name,
            "source_sha256": chunk.source_sha256,

            # ==========================================
            # 3. 原文定位
            # ==========================================

            "section": chunk.section,
            "start_line": chunk.start_line,
            "end_line": chunk.end_line,

            # 原始证据内容
            "quote": chunk.text,

            # ==========================================
            # 4. 兼容原有 Citation 协议
            # ==========================================

            "score": result.score,

            "score_type": (
                "dense"
                if result.dense_rank is not None
                else "bm25"
            ),

            # 最终排序
            "rank": result.rank,

            # ==========================================
            # 5. Dense Retrieval
            # ==========================================

            "dense_score": result.dense_score,

            "dense_rank": result.dense_rank,

            # ==========================================
            # 6. BM25 Retrieval
            # ==========================================

            "bm25_score": result.bm25_score,

            "bm25_rank": result.bm25_rank,

            # ==========================================
            # 7. RRF Fusion
            # ==========================================

            "rrf_score": result.rrf_score,

            "rrf_rank": result.rrf_rank,

            # ==========================================
            # 8. Reranker
            # ==========================================

            "rerank_score": result.rerank_score,

            # ==========================================
            # 9. 原始文件下载路径
            # ==========================================

            "download_path": build_download_path(
                chunk.doc_id
            ),
        }
        if chunk.page:
            evidence = citations[citation_id]
            evidence.update(page=chunk.page, content_type=chunk.content_type)
            if chunk.asset_name:
                evidence["asset_path"] = (
                    f"/knowledge/documents/{quote(chunk.doc_id, safe='')}/assets/"
                    f"{quote(chunk.asset_name, safe='')}"
                )

    return citations


# --------------------------------------------------
# 3. 构造供 LLM 使用的知识上下文
# --------------------------------------------------

def build_context(
    citations: dict[str, dict],
) -> str:
    """将引用证据转换为供 LLM 阅读的文本。"""

    if not citations:
        return "未检索到知识库证据。"

    evidence_list = []

    for citation_id, evidence in citations.items():

        evidence_list.append({
            "source_id": citation_id,
            "document": evidence["title"],
            "section": evidence["section"],
            "content": evidence["quote"],
        })
        if evidence.get("page"):
            evidence_list[-1].update(page=evidence["page"], content_type=evidence["content_type"])
            if evidence.get("asset_path"):
                evidence_list[-1]["has_image"] = True

    return json.dumps(
        evidence_list,
        ensure_ascii=False,
        indent=2,
    )
