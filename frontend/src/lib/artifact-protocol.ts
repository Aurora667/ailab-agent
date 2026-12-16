/**
 * AILab Native / PTC Artifact Protocol.
 *
 * 将 PTC 聚合产物投影为原有业务消息，
 * 供文件解析器与引用解析器使用。
 *
 * 不修改真实 Graph State。
 */

type JsonObject = Record<string, unknown>;

export function asArtifactRecord(
  value: unknown,
): JsonObject | null {
  if (
    !value ||
    typeof value !== "object" ||
    Array.isArray(value)
  ) {
    return null;
  }

  return value as JsonObject;
}

const ARTIFACT_TOOL_NAMES = {
  ailab_generated_files: "run_workspace_agent",
  ailab_knowledge_citations: "query_knowledge_agent",
} as const;

type BusinessArtifactType =
  keyof typeof ARTIFACT_TOOL_NAMES;

/**
 * 将 Native 和 PTC 消息统一投影为
 * 原有 Artifact 解析器能够识别的消息。
 *
 * Native 消息保持不变。
 * PTC 消息额外展开内部业务 Artifact。
 */
export function projectAILabArtifactMessages<T>(
  messages: readonly T[],
): T[] {

  const result: T[] = [];

  for (const value of messages) {

    // 原始消息始终保留。
    result.push(value);

    const message = asArtifactRecord(value);

    if (
      !message ||
      message.type !== "tool" ||
      message.name !== "run_code" ||
      message.status === "error"
    ) {
      continue;
    }

    const envelope = asArtifactRecord(
      message.artifact
    );

    if (
      !envelope ||
      envelope.type !== "ailab_ptc_artifacts" ||
      envelope.version !== 1 ||
      typeof envelope.thread_id !== "string" ||
      envelope.parent_call_id !== message.tool_call_id ||
      !Array.isArray(envelope.entries)
    ) {
      continue;
    }

    for (const rawEntry of envelope.entries) {

      const entry = asArtifactRecord(rawEntry);

      if (!entry) continue;

      const payload = asArtifactRecord(
        entry.artifact
      );

      if (!payload) continue;

      if (
        payload.type !== "ailab_generated_files" &&
        payload.type !== "ailab_knowledge_citations"
      ) {
        continue;
      }

      const artifactType =
        payload.type as BusinessArtifactType;

      const expectedToolName =
        ARTIFACT_TOOL_NAMES[artifactType];

      if (
        entry.tool_name !== expectedToolName ||
        typeof entry.tool_call_id !== "string"
      ) {
        continue;
      }

      // 文件产物必须属于对应的会话。
      if (
        artifactType === "ailab_generated_files" &&
        payload.thread_id !== envelope.thread_id
      ) {
        continue;
      }

      // 仅供前端业务解析器使用的投影消息。
      const projected = {
        ...message,

        id: `ailab-projected-${entry.tool_call_id}`,

        type: "tool",

        name: expectedToolName,

        tool_call_id: entry.tool_call_id,

        content: "",

        artifact: payload,
      };

      result.push(projected as unknown as T);
    }
  }

  return result;
}