export const MAX_WORKSPACE_FILE_BYTES =
  20 * 1024 * 1024;

const FILE_ID_PATTERN = /^[0-9a-f]{32}$/;

const SCOPE_PATTERN =
  /^[a-z0-9][a-z0-9_-]{0,63}$/;

const ATTACHMENT_START =
  "\n\n[AILAB_WORKSPACE_ATTACHMENT_V1]\n";

const ATTACHMENT_END =
  "\n[/AILAB_WORKSPACE_ATTACHMENT_V1]";

export const WORKSPACE_FILE_TYPES: Readonly<
  Record<string, string>
> = {
  ".xlsx":
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",

  ".csv": "text/csv",
  ".txt": "text/plain",
  ".md": "text/markdown",
  ".json": "application/json",

  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
};


export function getWorkspaceMediaType(
  filename: string,
): string | undefined {

  const index = filename.lastIndexOf(".");

  if (index < 0) return undefined;

  const suffix = filename
    .slice(index)
    .toLowerCase();

  return WORKSPACE_FILE_TYPES[suffix];
}


export function isWorkspaceFilename(
  filename: string,
): boolean {

  return getWorkspaceMediaType(filename) !== undefined;
}


export const WORKSPACE_FILE_ACCEPT =
  Object.keys(WORKSPACE_FILE_TYPES).join(",");
export interface WorkspaceAttachment {

  kind: "upload";

  file_id: string;

  thread_id: string;

  filename: string;

  size_bytes: number;
}


// ==================================================
// 1. Metadata validation
// ==================================================

export function isWorkspaceAttachment(
  value: unknown,
): value is WorkspaceAttachment {

  if (!value || typeof value !== "object") {
    return false;
  }

  const item = value as Record<string, unknown>;

  return (

    item.kind === "upload" &&

    typeof item.file_id === "string" &&

    FILE_ID_PATTERN.test(item.file_id) &&

    typeof item.thread_id === "string" &&

    SCOPE_PATTERN.test(item.thread_id) &&

    typeof item.filename === "string" &&

    item.filename.length > 0 &&

    item.filename.length <= 120 &&

    isWorkspaceFilename(item.filename) &&

    typeof item.size_bytes === "number" &&

    Number.isSafeInteger(item.size_bytes) &&

    item.size_bytes > 0 &&

    item.size_bytes <= MAX_WORKSPACE_FILE_BYTES
  );
}


// ==================================================
// 2. Upload an entire original file
// ==================================================

export async function uploadWorkspaceFile(

  file: File,

  threadId: string,

  signal?: AbortSignal,

): Promise<WorkspaceAttachment> {

  if (!isWorkspaceFilename(file.name)) {
    throw new Error("当前文件类型暂不支持");
  }

  if (
    file.size <= 0 ||
    file.size > MAX_WORKSPACE_FILE_BYTES
  ) {

    throw new Error("文件大小必须在 20 MiB 以内");
  }

  const formData = new FormData();

  formData.append("file", file);

  const query = new URLSearchParams({
    threadId,
  });

  const response = await fetch(
    `/api/workspace?${query.toString()}`,
    {
      method: "POST",
      body: formData,
      signal,
    },
  );

  if (!response.ok) {

    const error = await response.json().catch(
      () => null
    );

    throw new Error(

      typeof error?.detail === "string"

        ? error.detail

        : `文件上传失败 (${response.status})`
    );
  }

  const result: unknown = await response.json();

  if (
    !isWorkspaceAttachment(result) ||
    result.thread_id !== threadId ||
    result.size_bytes !== file.size
  ) {

    throw new Error("后端返回了无效文件信息");
  }

  // Only keep metadata needed by the conversation.
  return {

    kind: "upload",

    file_id: result.file_id,

    thread_id: result.thread_id,

    filename: result.filename,

    size_bytes: result.size_bytes,
  };
}


// ==================================================
// 3. Encode attachment in HumanMessage
// ==================================================

export function buildWorkspaceMessageText(

  text: string,

  attachment: WorkspaceAttachment,

): string {

  return (

    text

    + ATTACHMENT_START

    + JSON.stringify(attachment)

    + ATTACHMENT_END
  );
}


// ==================================================
// 4. Restore attachment from historical messages
// ==================================================

export function splitWorkspaceMessageText(
  value: string,
): {

  text: string;

  attachment: WorkspaceAttachment | null;

} {

  const index = value.lastIndexOf(
    ATTACHMENT_START
  );

  if (
    index < 0 ||
    !value.endsWith(ATTACHMENT_END)
  ) {

    return {
      text: value,
      attachment: null,
    };
  }

  try {

    const metadataText = value.slice(

      index + ATTACHMENT_START.length,

      value.length - ATTACHMENT_END.length,
    );

    const attachment: unknown = JSON.parse(
      metadataText
    );

    if (!isWorkspaceAttachment(attachment)) {

      return {
        text: value,
        attachment: null,
      };
    }

    return {

      text: value.slice(0, index),

      attachment,
    };

  } catch {

    return {
      text: value,
      attachment: null,
    };
  }
}


// ==================================================
// 5. Download URL
// ==================================================

export function workspaceDownloadUrl(

  threadId: string,

  fileId: string,

  taskId?: string,

): string {

  const query = new URLSearchParams({

    threadId,

    fileId,
  });

  if (taskId) {
    query.set("taskId", taskId);
  }

  return `/api/workspace?${query.toString()}`;
}


// ==================================================
// 6. Display file size
// ==================================================

export function formatWorkspaceFileSize(
  bytes: number,
): string {

  if (bytes < 1024) {
    return `${bytes} B`;
  }

  if (bytes < 1024 * 1024) {

    return `${(bytes / 1024).toFixed(1)} KiB`;
  }

  return `${(bytes / 1024 / 1024).toFixed(1)} MiB`;
}