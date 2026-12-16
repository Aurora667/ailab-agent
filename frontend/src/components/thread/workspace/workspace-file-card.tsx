
"use client";

import {
  Download,
  FileSpreadsheet,
  FileImage,
  FileText,
  FileJson,
  X,
} from "lucide-react";

import {
  type WorkspaceAttachment,
  formatWorkspaceFileSize,
  workspaceDownloadUrl,
} from "@/lib/workspace-files";

import type {
  WorkspaceGeneratedFile,
} from "@/lib/workspace-artifacts";


interface WorkspaceFileCardProps {
  file: WorkspaceAttachment | WorkspaceGeneratedFile;
  onRemove?: () => void;
}


// ==================================================
// 1. File type presentation
// ==================================================

function getFilePresentation(filename: string) {

  const suffix = filename
    .split(".")
    .pop()
    ?.toLowerCase();

  switch (suffix) {

    case "xlsx":
    case "csv":
      return {
        Icon: FileSpreadsheet,
        label: suffix.toUpperCase(),
        background: "bg-emerald-50",
        color: "text-emerald-600",
      };

    case "png":
    case "jpg":
    case "jpeg":
    case "webp":
      return {
        Icon: FileImage,
        label: suffix.toUpperCase(),
        background: "bg-blue-50",
        color: "text-blue-600",
      };

    case "json":
      return {
        Icon: FileJson,
        label: "JSON",
        background: "bg-amber-50",
        color: "text-amber-600",
      };

    default:
      return {
        Icon: FileText,
        label: suffix?.toUpperCase() || "FILE",
        background: "bg-gray-100",
        color: "text-gray-600",
      };
  }
}


// ==================================================
// 2. Unified file card
// ==================================================

export function WorkspaceFileCard({
  file,
  onRemove,
}: WorkspaceFileCardProps) {

  const isGenerated = file.kind === "artifact";

  const {
    Icon,
    label,
    background,
    color,
  } = getFilePresentation(file.filename);

  const downloadUrl = workspaceDownloadUrl(
    file.thread_id,
    file.file_id,
    file.kind === "artifact"
      ? file.task_id
      : undefined,
  );

  return (
    <div
      className="
        relative flex min-w-0 max-w-full
        w-[280px] items-center gap-3
        rounded-xl border bg-white p-3
        text-gray-900 shadow-sm
      "
    >
      <div
        className={`
          flex size-11 shrink-0
          items-center justify-center
          rounded-lg ${background}
        `}
      >
        <Icon className={`size-6 ${color}`} />
      </div>

      <div className="min-w-0 flex-1">

        <div
          title={file.filename}
          className="truncate text-left text-sm font-medium"
        >
          {file.filename}
        </div>

        <div className="mt-1 text-left text-xs text-gray-500">

          {label} · {formatWorkspaceFileSize(file.size_bytes)}

        </div>

        {isGenerated && (
          <div className="mt-1 text-xs text-gray-400">
            生成文件
          </div>
        )}

      </div>

      {onRemove ? (
        <button
          type="button"
          onClick={onRemove}
          aria-label="移除附件"
          title="移除附件"
          className="
            flex size-6 shrink-0
            items-center justify-center
            rounded-full text-gray-500
            hover:bg-gray-100
            hover:text-gray-900
          "
        >
          <X className="size-4" />
        </button>
      ) : (
        <a
          href={downloadUrl}
          download={file.filename}
          title={
            isGenerated
              ? "下载生成文件"
              : "下载原始文件"
          }
          aria-label={`下载 ${file.filename}`}
          className="
            flex size-8 shrink-0
            items-center justify-center
            rounded-lg text-gray-500
            hover:bg-gray-100
            hover:text-gray-900
          "
        >
          <Download className="size-4" />
        </a>
      )}
    </div>
  );
}