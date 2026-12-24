
"""
AILab RAG - 核心数据结构。

KnowledgeDocument：完整文档及元数据。
DocumentChunk：切分后的文本及原文定位信息。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class KnowledgeDocument:
    """加载后的完整知识库文档。"""

    doc_id: str
    title: str
    version: str
    department: str
    status: str
    classification: str
    effective_date: str

    file_name: str
    source_sha256: str

    body_lines: tuple[str, ...]
    body_start_line: int


@dataclass(frozen=True)
class DocumentChunk:
    """带有原文定位信息的文档片段。"""

    chunk_id: str
    doc_id: str
    title: str
    version: str

    file_name: str
    source_sha256: str

    section: str

    start_line: int
    end_line: int

    text: str
    content_type: str = "text"
    page: int = 0
    asset_name: str = ""

    @property
    def embedding_text(self) -> str:
        """生成包含文档标题与章节上下文的向量化文本。"""

        if self.section == self.title:
            return f"{self.title}\n\n{self.text}"

        return (
            f"{self.title}\n"
            f"{self.section}\n\n"
            f"{self.text}"
        )

@dataclass(frozen=True)
class RetrievedChunk:
    """多阶段检索返回的结构化知识片段。"""

    chunk: DocumentChunk

    # 兼容原有 Citation 协议
    # Dense 召回时为 COSINE Score
    # 仅 BM25 召回时为 BM25 Score
    score: float

    # 当前阶段排名
    rank: int

    # Dense Retrieval
    dense_rank: int | None = None

    # Reranker
    rerank_score: float | None = None

    # BM25 Retrieval
    bm25_score: float | None = None

    bm25_rank: int | None = None

    # RRF Fusion
    rrf_score: float | None = None

    rrf_rank: int | None = None

    @property
    def dense_score(self) -> float | None:

        if self.dense_rank is None:
            return None

        return self.score
