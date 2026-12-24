export const runtime = "nodejs";

const BACKEND = (
  process.env.WORKSPACE_API_BASE_URL ||
  "http://127.0.0.1:2025"
).replace(/\/+$/, "");

const MAX_REQUEST_BYTES = 21 * 1024 * 1024;

const SCOPE_PATTERN = /^[a-z0-9][a-z0-9_-]{0,63}$/;

const FILE_ID_PATTERN = /^[0-9a-f]{32}$/;


// ==================================================
// 1. Common helpers
// ==================================================

function errorResponse(
  detail: string,
  status: number,
) {
  return Response.json(
    { detail },
    { status },
  );
}

function getToken() {
  return process.env.AILAB_WORKSPACE_API_TOKEN;
}

function isCrossOrigin(request: Request) {
  const site = request.headers.get("sec-fetch-site");

  return site === "cross-site" || site === "same-site";
}

function forwardResponse(response: Response) {
  const headers = new Headers();

  for (const name of [
    "content-type",
    "content-disposition",
  ]) {
    const value = response.headers.get(name);

    if (value) {
      headers.set(name, value);
    }
  }

  headers.set("Cache-Control", "private, no-store");
  headers.set("X-Content-Type-Options", "nosniff");

  return new Response(response.body, {
    status: response.status,
    headers,
  });
}


// ==================================================
// 2. Upload original file
// ==================================================

export async function POST(request: Request) {

  if (isCrossOrigin(request)) {
    return errorResponse("Forbidden request", 403);
  }

  const token = getToken();

  if (!token) {
    return errorResponse(
      "Workspace API token is not configured",
      503,
    );
  }

  const url = new URL(request.url);

  const threadId =
    url.searchParams.get("threadId");

  if (!threadId || !SCOPE_PATTERN.test(threadId)) {
    return errorResponse("Invalid thread ID", 400);
  }

  const contentType =
    request.headers.get("content-type") || "";

  if (!contentType.toLowerCase().startsWith(
    "multipart/form-data"
  )) {
    return errorResponse(
      "Expected multipart/form-data",
      415,
    );
  }

  const declaredSize = Number(
    request.headers.get("content-length") || 0
  );

  if (declaredSize > MAX_REQUEST_BYTES) {
    return errorResponse("Upload too large", 413);
  }

  try {

    // Read the actual request body with a hard limit.
    const reader = request.body?.getReader();

    if (!reader) {
      return errorResponse("Empty request", 400);
    }

    const chunks: Uint8Array[] = [];

    let totalSize = 0;

    try {

      while (true) {

        const { done, value } = await reader.read();

        if (done) break;

        totalSize += value.byteLength;

        if (totalSize > MAX_REQUEST_BYTES) {

          await reader.cancel();

          return errorResponse(
            "Upload too large",
            413,
          );
        }

        chunks.push(value);
      }

    } finally {
      reader.releaseLock();
    }

    const body = new Uint8Array(totalSize);

    let offset = 0;

    for (const chunk of chunks) {

      body.set(chunk, offset);

      offset += chunk.byteLength;
    }

    const response = await fetch(
      `${BACKEND}/workspace/threads/${threadId}/uploads`,
      {
        method: "POST",

        headers: {
          "Content-Type": contentType,
          "X-Workspace-Token": token,
        },

        body: body.buffer,

        cache: "no-store",

        redirect: "error",

        signal: request.signal,
      },
    );

    return forwardResponse(response);

  } catch {

    return errorResponse(
      "Workspace upload failed",
      502,
    );
  }
}


// ==================================================
// 3. Download original files or generated artifacts
// ==================================================

export async function GET(request: Request) {

  if (isCrossOrigin(request)) {
    return errorResponse("Forbidden request", 403);
  }

  const token = getToken();

  if (!token) {
    return errorResponse(
      "Workspace API token is not configured",
      503,
    );
  }

  const url = new URL(request.url);

  const threadId =
    url.searchParams.get("threadId");

  const view = url.searchParams.get("view");
  if (view === "executions" || view === "execution-events") {
    if (!threadId || !SCOPE_PATTERN.test(threadId)) {
      return errorResponse("Invalid thread ID", 400);
    }
    try {
      const after = url.searchParams.get("after") ?? "0";
      if (!/^\d+$/.test(after)) return errorResponse("Invalid event cursor", 400);
      const suffix = view === "execution-events" ? `execution-events?after=${after}` : "executions";
      const response = await fetch(`${BACKEND}/workspace/threads/${threadId}/${suffix}`, {
        headers: { "X-Workspace-Token": token },
        cache: "no-store",
        redirect: "error",
        signal: request.signal,
      });
      return forwardResponse(response);
    } catch {
      return errorResponse("Task status unavailable", 502);
    }
  }

  const fileId =
    url.searchParams.get("fileId");

  const taskId =
    url.searchParams.get("taskId");

  if (
    !threadId ||
    !SCOPE_PATTERN.test(threadId) ||
    !fileId ||
    !FILE_ID_PATTERN.test(fileId) ||
    (taskId !== null && !FILE_ID_PATTERN.test(taskId))
  ) {

    return errorResponse(
      "Invalid file reference",
      400,
    );
  }

  const path = taskId

    ? `/workspace/threads/${threadId}/tasks/${taskId}/files/${fileId}/download`

    : `/workspace/threads/${threadId}/uploads/${fileId}/download`;

  try {

    const response = await fetch(
      `${BACKEND}${path}`,
      {
        method: "GET",

        headers: {
          "X-Workspace-Token": token,
        },

        cache: "no-store",

        redirect: "error",

        signal: request.signal,
      },
    );

    return forwardResponse(response);

  } catch {

    return errorResponse(
      "Workspace download failed",
      502,
    );
  }
}
