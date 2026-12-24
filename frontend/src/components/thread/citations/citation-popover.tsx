"use client";

import type { CitationDocument, CitationEvidence } from "./types";

export function buildAssetUrl(evidence: CitationEvidence, apiBaseUrl: string): string | null {
  const prefix = `/knowledge/documents/${encodeURIComponent(evidence.doc_id)}/assets/`;
  const path = evidence.asset_path;
  if (!path?.startsWith(prefix) || !/^[a-zA-Z0-9_-]+\.(png|jpe?g|webp)$/i.test(path.slice(prefix.length))) return null;
  try {
    const base = new URL(apiBaseUrl);
    if (base.protocol !== "http:" && base.protocol !== "https:") return null;
    return new URL(path, base).toString();
  } catch {
    return null;
  }
}

export function CitationFigures({ documents, apiBaseUrl }: Pick<CitationPopoverProps, "documents" | "apiBaseUrl">) {
  const figures = documents.flatMap(document => document.evidences).filter(evidence => evidence.content_type === "figure" && evidence.asset_path);
  if (!figures.length) return null;
  return <span className="my-3 block space-y-3">
    {figures.map(evidence => {
      const url = buildAssetUrl(evidence, apiBaseUrl);
      if (!url) return null;
      return <span key={evidence.chunk_id} className="block overflow-hidden rounded-lg border border-zinc-200 bg-white dark:border-zinc-700">
        <a href={url} target="_blank" rel="noreferrer" className="block p-3">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={url} alt={evidence.quote || "论文图片"} className="mx-auto max-h-[560px] max-w-full object-contain" loading="lazy" />
        </a>
        <span className="block border-t border-zinc-100 px-3 py-2 text-xs leading-relaxed text-zinc-600">{evidence.quote}</span>
      </span>;
    })}
  </span>;
}


// ============================================================
// 1. 组件参数
// ============================================================

interface CitationPopoverProps {
  documents: CitationDocument[];
  apiBaseUrl: string;
  id: string;
}


// ============================================================
// 2. 构造下载地址
// ============================================================

function buildDownloadUrl(
  document: CitationDocument,
  apiBaseUrl: string
): string | null {

  const expectedPath =
    `/knowledge/documents/` +
    `${encodeURIComponent(document.doc_id)}/download`;

  // 只允许已定义的知识库下载路径
  if (document.download_path !== expectedPath) {
    return null;
  }

  try {

    const base = new URL(apiBaseUrl);

    if (
      base.protocol !== "http:" &&
      base.protocol !== "https:"
    ) {
      return null;
    }

    return new URL(
      document.download_path,
      base
    ).toString();

  } catch {
    return null;
  }
}


// ============================================================
// 3. 下载图标
// ============================================================

function DownloadIcon() {
  return (
    <svg
      width="15"
      height="15"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className="shrink-0"
    >
      <path d="M12 3v12" />
      <path d="m7 10 5 5 5-5" />
      <path d="M5 16v4h14v-4" />
    </svg>
  );
}


// ============================================================
// 4. Citation Popover
// ============================================================

export function CitationPopover({
  documents,
  apiBaseUrl,
  id,
}: CitationPopoverProps) {

  if (documents.length === 0) {
    return null;
  }

  return (
    <span
      id={id}
      role="group"
      aria-label="知识库引用"
      className="
        block overflow-hidden rounded-xl
        border border-zinc-200
        bg-white text-zinc-900
        shadow-lg
        dark:border-zinc-700
        dark:bg-zinc-900
        dark:text-zinc-100
      "
    >

      {/* 卡片标题 */}
      <span
        className="
          block border-b
          border-zinc-100
          px-3 py-2
          text-xs text-zinc-500
          dark:border-zinc-800
          dark:text-zinc-400
        "
      >
        知识库引用 · {documents.length} 份文档
      </span>

      {/* 按文档展示引用 */}
      {documents.map((document, index) => {

        const downloadUrl = buildDownloadUrl(
          document,
          apiBaseUrl
        );

        return (
          <span
            key={`${document.doc_id}-${index}`}
            className="
              block border-b
              border-zinc-100
              p-3 last:border-b-0
              dark:border-zinc-800
            "
          >

            {/* 点击标题直接下载原始文件 */}
            {downloadUrl ? (
              <a
                href={downloadUrl}
                title={`下载 ${document.file_name}`}
                className="
                  flex items-start justify-between
                  gap-2 rounded-md
                  text-sm font-semibold
                  leading-5 no-underline
                  hover:text-blue-600
                  dark:hover:text-blue-400
                "
              >
                <span>{document.title}</span>

                <DownloadIcon />
              </a>
            ) : (
              <span className="block text-sm font-semibold">
                {document.title}
              </span>
            )}

            {/* 文档基础信息 */}
            <span
              className="
                mt-1 block text-[11px]
                text-zinc-500
                dark:text-zinc-400
              "
            >
              {document.file_name.toLowerCase().endsWith(".pdf")
                ? document.file_name
                : `${document.doc_id} · v${document.version} · Markdown`}
            </span>

            {/* 同一文档可以包含多个证据 */}
            {document.evidences.map((evidence) => (
              <span
                key={evidence.chunk_id}
                className="mt-3 block"
              >

                <span
                  className="
                    block text-[11px]
                    font-medium text-zinc-500
                    dark:text-zinc-400
                  "
                >
                  {evidence.section}
                  {" · "}
                  {evidence.page ? `第 ${evidence.page} 页` : `第 ${evidence.start_line}${evidence.start_line !== evidence.end_line ? `–${evidence.end_line}` : ""} 行`}
                </span>

                <span
                  className="
                    mt-1 block whitespace-pre-wrap
                    break-words text-xs leading-relaxed
                    text-zinc-700
                    dark:text-zinc-300
                  "
                >
                  {evidence.quote}
                </span>

              </span>
            ))}

          </span>
        );
      })}

    </span>
  );
}
