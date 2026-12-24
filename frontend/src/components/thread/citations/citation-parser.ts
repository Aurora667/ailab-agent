/**
 * AILab RAG Citation Parser
 *
 * 功能：
 * 1. 从 ToolMessage 提取引用证据
 * 2. 解析引用编号
 * 3. 匹配真实证据
 * 4. 按原始文档分组
 * 5. 生成引用标签名称
 *
 * 不负责 React UI 渲染。
 */
import {
  projectAILabArtifactMessages,
} from "@/lib/artifact-protocol";
import type {
  CitationEvidence,
  CitationMap,
  CitationDocument,
  CitationTextSegment,
} from "./types";


// ============================================================
// 1. Citation ID 格式
// ============================================================

const SOURCE_ID_PATTERN =
  /^S[0-9a-f]{12}_[1-9]\d*$/;


// ============================================================
// 2. 基础数据类型检查
// ============================================================

function isRecord(
  value: unknown
): value is Record<string, unknown> {

  return (
    typeof value === "object" &&
    value !== null &&
    !Array.isArray(value)
  );
}


function isCitationEvidence(
  value: unknown
): value is CitationEvidence {

  if (!isRecord(value)) {
    return false;
  }

  const stringFields = [
    "citation_id",
    "chunk_id",
    "doc_id",
    "title",
    "version",
    "file_name",
    "source_sha256",
    "section",
    "quote",
    "download_path",
  ];

  if (
    !stringFields.every(
      (field) =>
        typeof value[field] === "string"
    )
  ) {
    return false;
  }

  const evidence =
    value as unknown as CitationEvidence;

  // 校验证据编号
  if (
    !SOURCE_ID_PATTERN.test(
      evidence.citation_id
    )
  ) {
    return false;
  }

  // 校验原文行号
  const isPdf = /^pdf-[0-9a-f]{12}$/.test(evidence.doc_id);
  if (isPdf) {
    if (!Number.isInteger(evidence.page) || (evidence.page ?? 0) < 1 ||
      !["text", "figure", "table", "formula"].includes(evidence.content_type ?? "")) {
      return false;
    }
  } else if (
    !Number.isInteger(evidence.start_line) ||
    !Number.isInteger(evidence.end_line) ||
    evidence.start_line < 1 ||
    evidence.end_line < evidence.start_line
  ) {
    return false;
  }

  // 校验检索分数与排名
  if (
    !Number.isFinite(evidence.score) ||
    !Number.isInteger(evidence.rank) ||
    evidence.rank < 1
  ) {
    return false;
  }

  // 校验文档 ID
  if (!isPdf && !/^[A-Z]+-\d+$/.test(evidence.doc_id)) {
    return false;
  }

  // 校验下载路径
  const expectedPath =
    `/knowledge/documents/` +
    `${encodeURIComponent(evidence.doc_id)}/download`;

  if (
    evidence.download_path !== expectedPath
  ) {
    return false;
  }
  if (evidence.asset_path !== undefined) {
    const prefix = `/knowledge/documents/${encodeURIComponent(evidence.doc_id)}/assets/`;
    if (!isPdf || typeof evidence.asset_path !== "string" || !evidence.asset_path.startsWith(prefix) ||
      !/^[a-zA-Z0-9_-]+\.(png|jpe?g|webp)$/i.test(evidence.asset_path.slice(prefix.length))) {
      return false;
    }
  }

  return true;
}


// ============================================================
// 3. 从 ToolMessage 提取 Citation Map
// ============================================================

function extractNativeCitationMap(
  messages: readonly unknown[]
): CitationMap {

  const citations: CitationMap =
    Object.create(null);

  const conflicts = new Set<string>();

  for (const message of messages) {

    if (!isRecord(message)) {
      continue;
    }

    // 只处理知识库工具消息
    if (
      message.type !== "tool" ||
      (
        message.name !== "search_knowledge" &&
        message.name !== "query_knowledge_agent"
      )
    ) {
      continue;
    }

    const artifact = message.artifact;

    if (!isRecord(artifact)) {
      continue;
    }

    if (
      artifact.type !==
      "ailab_knowledge_citations"
    ) {
      continue;
    }

    if (!isRecord(artifact.citations)) {
      continue;
    }

    for (
      const [citationId, evidence]
      of Object.entries(artifact.citations)
    ) {

      // 检查引用数据是否合法
      if (!isCitationEvidence(evidence)) {
        continue;
      }

      if (
        citationId !== evidence.citation_id ||
        conflicts.has(citationId)
      ) {
        continue;
      }

      const previous = citations[citationId];

      // 防止同一编号对应不同证据
      if (
        previous &&
        (
          previous.chunk_id !== evidence.chunk_id ||
          previous.source_sha256 !==
            evidence.source_sha256 ||
          previous.quote !== evidence.quote
        )
      ) {

        delete citations[citationId];

        conflicts.add(citationId);

        continue;
      }

      citations[citationId] = evidence;
    }
  }

  return citations;
}


// ============================================================
// 4. 按原始文档分组
// ============================================================

export function groupCitationsByDocument(
  evidences: CitationEvidence[]
): CitationDocument[] {

  const documents = new Map<
    string,
    CitationDocument
  >();

  for (const evidence of evidences) {

    const documentKey =
      `${evidence.doc_id}:${evidence.source_sha256}`;

    let document = documents.get(
      documentKey
    );

    if (!document) {

      document = {
        doc_id: evidence.doc_id,

        title: evidence.title,

        version: evidence.version,

        file_name: evidence.file_name,

        download_path: evidence.download_path,

        evidences: [],
      };

      documents.set(
        documentKey,
        document
      );
    }

    // 相同 Chunk 不重复展示
    const exists = document.evidences.some(
      (item) =>
        item.chunk_id === evidence.chunk_id
    );

    if (!exists) {

      document.evidences.push(evidence);
    }
  }

  return Array.from(documents.values());
}


// ============================================================
// 5. 解析引用标记中的 Citation ID
// ============================================================


export function parseCitationIds(
  content: string
): string[] {

  const ids = content
    .split(",")
    .map((value) =>
      value
        .trim()

        // 兼容 Markdown 转义的下划线
        .replace(/\\_/g, "_")

        // 统一 search_id 中的十六进制字符
        .toLowerCase()

        // 将引用编号前缀恢复为大写 S
        .replace(/^s/, "S")
    );

  // 严格校验规范化后的 Citation ID
  if (
    ids.length === 0 ||
    ids.some(
      (id) => !SOURCE_ID_PATTERN.test(id)
    )
  ) {
    return [];
  }

  // 删除同一个标签中的重复引用
  return Array.from(new Set(ids));
}


// ============================================================
// 6. 解析包含引用标记的普通文本
// ============================================================

export function parseCitationText(
  text: string,
  citationMap: CitationMap
): CitationTextSegment[] {

  const segments: CitationTextSegment[] = [];

  const pattern =
    /\[\[([^\[\]\r\n]+)\]\]/g;

  let lastIndex = 0;

  for (const match of text.matchAll(pattern)) {

    const startIndex = match.index;

    if (startIndex === undefined) {
      continue;
    }

    const raw = match[0];

    // 添加引用前面的普通文本
    if (startIndex > lastIndex) {

      segments.push({
        type: "text",

        text: text.slice(
          lastIndex,
          startIndex
        ),
      });
    }

    const citationIds = parseCitationIds(
      match[1]
    );

    // 检查所有编号是否存在真实证据
    const allResolved =
      citationIds.length > 0 &&
      citationIds.every(
        (id) =>
          Object.prototype.hasOwnProperty.call(
            citationMap,
            id
          )
      );

    if (allResolved) {

      const evidences = citationIds.map(
        (id) => citationMap[id]
      );

      const documents =
        groupCitationsByDocument(evidences);

      segments.push({
        type: "citation",

        raw,

        citationIds,

        documents,
      });

    } else {

      // 无法匹配时保留原文
      // 不生成虚假引用卡片
      segments.push({
        type: "text",

        text: raw,
      });
    }

    lastIndex =
      startIndex + raw.length;
  }

  // 添加最后一段普通文本
  if (lastIndex < text.length) {

    segments.push({
      type: "text",

      text: text.slice(lastIndex),
    });
  }

  return segments;
}


// ============================================================
// 7. 生成前端引用标签名称
// ============================================================

export function getCitationLabel(
  documents: CitationDocument[]
): string {

  if (documents.length === 0) {
    return "";
  }

  const firstDocument = documents[0].file_name.toLowerCase().endsWith(".pdf")
    ? documents[0].file_name
    : documents[0].doc_id;

  if (documents.length === 1) {
    return firstDocument;
  }

  return (
    `${firstDocument} +` +
    `${documents.length - 1}`
  );
}
/**
 * Native / PTC Citation Artifact unified entry.
 */
export function extractCitationMap(
  ...args: Parameters<typeof extractNativeCitationMap>
): ReturnType<typeof extractNativeCitationMap> {

  const [messages, ...rest] = args;

  const projectedMessages =
    projectAILabArtifactMessages(messages);

  return extractNativeCitationMap(
    projectedMessages,
    ...rest,
  );
}
