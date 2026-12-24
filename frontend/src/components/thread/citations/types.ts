/**
 * AILab RAG Citation Types
 *
 * 与后端 Citation Metadata 保持一致。
 */

// ============================================================
// 1. 单条引用证据
// ============================================================

export interface CitationEvidence {
  citation_id: string;

  chunk_id: string;

  doc_id: string;

  title: string;

  version: string;

  file_name: string;

  source_sha256: string;

  section: string;

  start_line: number;

  end_line: number;
  page?: number;
  content_type?: "text" | "figure" | "table" | "formula";
  asset_path?: string;

  quote: string;

  score: number;

  rank: number;

  download_path: string;
}


// ============================================================
// 2. Citation ID 与证据映射
// ============================================================

export type CitationMap = Record<
  string,
  CitationEvidence
>;


// ============================================================
// 3. RAG ToolMessage Artifact
// ============================================================

export interface KnowledgeCitationArtifact {
  type: "ailab_knowledge_citations";

  search_id: string;

  query: string;

  citations: CitationMap;

  retrieval_ms: number;
}


// ============================================================
// 4. 按原始文档分组后的引用
// ============================================================

export interface CitationDocument {
  doc_id: string;

  title: string;

  version: string;

  file_name: string;

  download_path: string;

  evidences: CitationEvidence[];
}


// ============================================================
// 5. 普通文本片段
// ============================================================

export interface TextSegment {
  type: "text";

  text: string;
}


// ============================================================
// 6. 引用片段
// ============================================================

export interface CitationSegment {
  type: "citation";

  raw: string;

  citationIds: string[];

  documents: CitationDocument[];
}


// ============================================================
// 7. 文本解析结果
// ============================================================

export type CitationTextSegment =
  | TextSegment
  | CitationSegment;
