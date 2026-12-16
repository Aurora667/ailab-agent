import {
  isWorkspaceFilename,
  getWorkspaceMediaType,
} from "@/lib/workspace-files";

import {
  projectAILabArtifactMessages,
} from "@/lib/artifact-protocol";

const ID_PATTERN = /^[0-9a-f]{32}$/;

const MAX_ARTIFACT_BYTES = 50 * 1024 * 1024;


// ==================================================
// 1. Generated file metadata
// ==================================================

export interface WorkspaceGeneratedFile {

  kind: "artifact";

  task_id: string;

  thread_id: string;

  file_id: string;

  filename: string;

  size_bytes: number;

  media_type: string;
}


// ==================================================
// 2. Object helper
// ==================================================

function asRecord(
  value: unknown,
): Record<string, unknown> | null {

  if (
    !value ||
    typeof value !== "object" ||
    Array.isArray(value)
  ) {
    return null;
  }

  return value as Record<string, unknown>;
}


// ==================================================
// 3. Native Artifact Parser
// ==================================================

function extractNativeWorkspaceArtifacts(
  messages: readonly unknown[],
  messageIndex: number,
  threadId: string | null,
): WorkspaceGeneratedFile[] {

  if (
    !threadId ||
    messageIndex < 0 ||
    messageIndex >= messages.length
  ) {
    return [];
  }

  const current = asRecord(
    messages[messageIndex]
  );

  if (!current || current.type !== "ai") {
    return [];
  }

  // 不向中间工具调用消息挂载文件。
  if (
    Array.isArray(current.tool_calls) &&
    current.tool_calls.length > 0
  ) {
    return [];
  }

  const files =
    new Map<string, WorkspaceGeneratedFile>();

  // 仅扫描当前回答所属的消息区间。
  for (
    let i = messageIndex - 1;
    i >= 0;
    i--
  ) {

    const message = asRecord(messages[i]);

    if (!message) continue;

    if (message.type === "human") {
      break;
    }

    // 不重复展示此前回答已经交付的文件。
    if (
      message.type === "ai" &&
      (
        !Array.isArray(message.tool_calls) ||
        message.tool_calls.length === 0
      )
    ) {
      break;
    }

    if (
      message.type !== "tool" ||
      message.name !== "run_workspace_agent" ||
      message.status === "error"
    ) {
      continue;
    }

    const artifact = asRecord(
      message.artifact
    );

    if (
      !artifact ||
      artifact.type !== "ailab_generated_files" ||
      artifact.thread_id !== threadId ||
      typeof artifact.task_id !== "string" ||
      !ID_PATTERN.test(artifact.task_id) ||
      !Array.isArray(artifact.files)
    ) {
      continue;
    }

    for (const value of artifact.files) {

      const file = asRecord(value);

      if (!file) continue;

      if (
        typeof file.file_id !== "string" ||
        !ID_PATTERN.test(file.file_id) ||
        typeof file.filename !== "string" ||
        file.filename.length === 0 ||
        file.filename.length > 120 ||
        !isWorkspaceFilename(file.filename) ||
        typeof file.size_bytes !== "number" ||
        !Number.isSafeInteger(file.size_bytes) ||
        file.size_bytes <= 0 ||
        file.size_bytes > MAX_ARTIFACT_BYTES ||
        typeof file.media_type !== "string" ||
        file.media_type !==
          getWorkspaceMediaType(file.filename)
      ) {
        continue;
      }

      const key =
        `${artifact.task_id}:${file.file_id}`;

      if (files.has(key)) continue;

      files.set(key, {

        kind: "artifact",

        task_id: artifact.task_id,

        thread_id: threadId,

        file_id: file.file_id,

        filename: file.filename,

        size_bytes: file.size_bytes,

        media_type: file.media_type,
      });
    }
  }

  return Array.from(
    files.values()
  ).reverse();
}


// ==================================================
// 4. Native / PTC unified entry
// ==================================================

export function extractWorkspaceArtifacts(
  messages: readonly unknown[],
  messageIndex: number,
  threadId: string | null,
): WorkspaceGeneratedFile[] {

  if (
    !threadId ||
    messageIndex < 0 ||
    messageIndex >= messages.length
  ) {
    return [];
  }

  // 仅投影当前回答及其之前的历史消息。
  const availableMessages = messages.slice(
    0,
    messageIndex + 1,
  );

  const projectedMessages =
    projectAILabArtifactMessages(
      availableMessages
    );

  // PTC 展开后，消息索引可能发生变化。
  // 当前 AIMessage 仍然位于数组末尾。
  const projectedIndex =
    projectedMessages.length - 1;

  return extractNativeWorkspaceArtifacts(
    projectedMessages,
    projectedIndex,
    threadId,
  );
}