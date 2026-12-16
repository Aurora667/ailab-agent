const BACKEND = (
  process.env.SKILLS_API_BASE_URL ||
  "http://127.0.0.1:2025"
).replace(/\/+$/, "");

const ROOT = `${BACKEND}/mcp-manager`;


// ==================================================
// 统一请求转发
// ==================================================

async function forward(
  path: string,
  method: string,
  request?: Request,
) {

  try {

    let body: string | undefined;

    if (request) {

      body = await request.text();

      if (
        new TextEncoder().encode(body).length >
        256 * 1024
      ) {

        return Response.json(
          { detail: "MCP 配置过大" },
          { status: 413 },
        );

      }

    }

    const response = await fetch(
      `${ROOT}${path}`,
      {
        method,
        cache: "no-store",

        headers: body !== undefined
          ? { "Content-Type": "application/json" }
          : undefined,

        body,
      },
    );

    return new Response(
      await response.arrayBuffer(),
      {
        status: response.status,

        headers: {
          "Content-Type": "application/json; charset=utf-8",
          "Cache-Control": "no-store",
        },
      },
    );

  } catch {

    return Response.json(
      { detail: "无法连接 MCP 管理后端" },
      { status: 502 },
    );

  }

}


// ==================================================
// 获取已安装服务
// ==================================================

export async function GET() {

  return forward("", "GET");

}


// ==================================================
// 解析 / 连接测试 / 安装
// ==================================================

export async function POST(request: Request) {

  const action = new URL(
    request.url,
  ).searchParams.get("action");

  if (
    action !== "parse" &&
    action !== "discover" &&
    action !== "install"
  ) {

    return Response.json(
      { detail: "不支持的 MCP 操作" },
      { status: 400 },
    );

  }

  return forward(
    `/${action}`,
    "POST",
    request,
  );

}


// ==================================================
// 校验服务名称
// ==================================================

function getName(request: Request) {

  const name = new URL(
    request.url,
  ).searchParams.get("name");

  if (
    !name ||
    name.length > 64 ||
    !/^[a-zA-Z0-9][a-zA-Z0-9_-]*$/.test(name)
  ) {

    return null;

  }

  return encodeURIComponent(name);

}


// ==================================================
// 修改启用状态及工具权限
// ==================================================

export async function PATCH(request: Request) {

  const name = getName(request);

  if (!name) {

    return Response.json(
      { detail: "无效的 MCP 服务名称" },
      { status: 400 },
    );

  }

  return forward(
    `/${name}`,
    "PATCH",
    request,
  );

}


// ==================================================
// 删除服务
// ==================================================

export async function DELETE(request: Request) {

  const name = getName(request);

  if (!name) {

    return Response.json(
      { detail: "无效的 MCP 服务名称" },
      { status: 400 },
    );

  }

  return forward(
    `/${name}`,
    "DELETE",
  );

}