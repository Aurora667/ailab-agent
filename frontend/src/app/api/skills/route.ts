const BACKEND = (
  process.env.SKILLS_API_BASE_URL ||
  "http://127.0.0.1:2025"
).replace(/\/+$/, "");

// 为 multipart 边界和 JSON 编码预留空间
const MAX_REQUEST_BYTES = 8 * 1024 * 1024;


// ==================================================
// 统一处理后端响应
// ==================================================

async function forwardResponse(response: Response) {

  return new Response(await response.arrayBuffer(), {

    status: response.status,

    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },

  });
}


// ==================================================
// 1. 获取已安装技能
// ==================================================

export async function GET() {

  try {

    const response = await fetch(
      `${BACKEND}/skills`,
      {
        cache: "no-store",
      }
    );

    return await forwardResponse(response);

  } catch {

    return Response.json(
      { detail: "无法连接技能管理后端" },
      { status: 502 }
    );

  }
}


// ==================================================
// 2. 导入 MD / Folder / ZIP
// ==================================================

export async function POST(request: Request) {

  try {

    const contentType =
      request.headers.get("content-type") || "";

    const isMultipart =
      contentType.toLowerCase().startsWith(
        "multipart/form-data"
      );

    const isJson =
      contentType.toLowerCase().startsWith(
        "application/json"
      );

    if (!isMultipart && !isJson) {

      return Response.json(
        { detail: "不支持的上传格式" },
        { status: 415 }
      );

    }

    // ----------------------------------------------
    // 检查请求大小
    // ----------------------------------------------

    const declaredSize = Number(
      request.headers.get("content-length") || 0
    );

    if (declaredSize > MAX_REQUEST_BYTES) {

      return Response.json(
        { detail: "上传请求过大" },
        { status: 413 }
      );

    }

    // ----------------------------------------------
    // 读取请求体，并限制实际大小
    // ----------------------------------------------

    const reader = request.body?.getReader();

    if (!reader) {

      return Response.json(
        { detail: "请求体不能为空" },
        { status: 400 }
      );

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

          return Response.json(
            { detail: "上传请求过大" },
            { status: 413 }
          );

        }

        chunks.push(value);

      }

    } finally {

      reader.releaseLock();

    }

    // 合并请求字节
    const body = new Uint8Array(totalSize);

    let offset = 0;

    for (const chunk of chunks) {

      body.set(chunk, offset);

      offset += chunk.byteLength;

    }

    // ----------------------------------------------
    // 根据 Content-Type 选择后端接口
    // ----------------------------------------------

    const endpoint = isMultipart
      ? "/skills/import/package"
      : "/skills/import";

    const response = await fetch(
      `${BACKEND}${endpoint}`,
      {
        method: "POST",

        headers: {
          // 保留 multipart 原始 boundary
          "Content-Type": contentType,
        },

        body: body.buffer,

        cache: "no-store",
      }
    );

    return await forwardResponse(response);

  } catch {

    return Response.json(
      { detail: "技能导入请求失败" },
      { status: 502 }
    );

  }
}
// ==================================================
// 3. 删除指定 Skill
// ==================================================

export async function DELETE(request: Request) {

  try {

    const url = new URL(request.url);

    const name = url.searchParams.get("name");

    if (
      !name ||
      name.length > 64 ||
      !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(name)
    ) {

      return Response.json(
        { detail: "无效的技能名称" },
        { status: 400 }
      );

    }

    const response = await fetch(
      `${BACKEND}/skills/${encodeURIComponent(name)}`,
      {
        method: "DELETE",
        cache: "no-store",
      }
    );

    return await forwardResponse(response);

  } catch {

    return Response.json(
      { detail: "技能删除请求失败" },
      { status: 502 }
    );

  }
}