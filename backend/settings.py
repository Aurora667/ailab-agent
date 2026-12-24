
import os
from pathlib import Path

from dotenv import load_dotenv


# ============================================================
# 1. 项目路径配置
# ============================================================

BACKEND_DIR = Path(__file__).resolve().parent

PROJECT_DIR = BACKEND_DIR.parent

WORKSPACE_DIR = PROJECT_DIR.parent

ENV_FILE = WORKSPACE_DIR / ".env"

PROMPTS_DIR = BACKEND_DIR / "prompts"

KNOWLEDGE_DIR = BACKEND_DIR / "knowledge"


# ============================================================
# 2. 加载环境变量
# ============================================================

load_dotenv(ENV_FILE)


# ============================================================
# 3. 模型供应商配置
# ============================================================

MODEL_PROVIDER = os.getenv(
    "MODEL_PROVIDER",
    "deepseek",
).strip().lower()


# ============================================================
# 4. DeepSeek API 配置
# ============================================================

DEEPSEEK_MODEL_NAME = os.getenv(
    "DEEPSEEK_MODEL_NAME",
    "deepseek-flash",
)

MODEL_TEMPERATURE = 0
CONTEXT_WINDOW_TOKENS = 500_000

# 保留旧配置名称，兼容尚未迁移的模块
MODEL_NAME = DEEPSEEK_MODEL_NAME


# ============================================================
# 5. vLLM 配置
# ============================================================

VLLM_MODEL_NAME = os.getenv(
    "VLLM_MODEL_NAME",
    "Qwen4-35B-A3B-FP8",
)

VLLM_BASE_URL = os.getenv(
    "VLLM_BASE_URL",
    "http://127.0.0.1:18000/v1",
)

VLLM_API_KEY = os.getenv(
    "VLLM_API_KEY",
    "EMPTY",
)

VLLM_TIMEOUT = float(
    os.getenv("VLLM_TIMEOUT", "300")
)

VLLM_CONNECT_TIMEOUT = float(os.getenv("VLLM_CONNECT_TIMEOUT", "10"))
VLLM_MAX_RETRIES = int(os.getenv("VLLM_MAX_RETRIES", "2"))

VLLM_MAX_TOKENS = int(
    os.getenv("VLLM_MAX_TOKENS", "8192")
)


# ============================================================
# 6. Model Factory
# ============================================================

def create_deepseek_model():
    """创建 DeepSeek 云端模型。"""

    from langchain_deepseek import ChatDeepSeek

    return ChatDeepSeek(
        model=DEEPSEEK_MODEL_NAME,
        temperature=MODEL_TEMPERATURE,
    )


def create_vllm_model():
    """创建 vLLM OpenAI-compatible 模型。"""

    import httpx
    from langchain_openai import ChatOpenAI

    timeout = httpx.Timeout(VLLM_TIMEOUT, connect=VLLM_CONNECT_TIMEOUT)

    return ChatOpenAI(
        model=VLLM_MODEL_NAME,
        base_url=VLLM_BASE_URL,
        api_key=VLLM_API_KEY,
        use_responses_api=False,
        stream_usage=True,
        timeout=timeout,
        max_retries=VLLM_MAX_RETRIES,
        max_tokens=VLLM_MAX_TOKENS,
        # vLLM is reached through the campus LAN or the Tailscale subnet route.
        # Keep the OS route for this client even if Windows has a web proxy.
        http_client=httpx.Client(trust_env=False, timeout=timeout),
        http_async_client=httpx.AsyncClient(trust_env=False, timeout=timeout),
    )


def create_model(provider: str | None = None):
    """根据模型供应商创建统一 Chat Model。"""

    provider = (
        provider or MODEL_PROVIDER
    ).strip().lower()

    if provider == "deepseek":
        return create_deepseek_model()

    if provider == "vllm":
        return create_vllm_model()

    raise ValueError(
        f"Unsupported model provider: {provider}"
    )


# ============================================================
# 7. Harness Profile
# ============================================================

def get_model_profile_key(model) -> str:
    """根据实际模型适配器获取 Harness Profile Key。"""

    from langchain_deepseek import ChatDeepSeek
    from langchain_openai import ChatOpenAI

    if isinstance(model, ChatDeepSeek):
        return f"deepseek:{model.model_name}"

    if isinstance(model, ChatOpenAI):
        return f"openai:{model.model_name}"

    raise ValueError(
        f"Unsupported model class: {type(model).__name__}"
    )


# ============================================================
# 8. Observability
# ============================================================

def create_observability():
    """初始化 Langfuse 客户端和回调处理器。"""

    from langfuse import get_client
    from langfuse.langchain import CallbackHandler

    langfuse = get_client()

    handler = CallbackHandler()

    return langfuse, handler


# ============================================================
# 9. Prompt 加载工具
# ============================================================

def load_prompt(filename: str) -> str:
    """读取 prompts 目录下的提示词文件。"""

    prompt_path = PROMPTS_DIR / filename

    if not prompt_path.is_file():
        raise FileNotFoundError(
            f"Prompt 文件不存在：{prompt_path}"
        )

    content = prompt_path.read_text(
        encoding="utf-8"
    ).strip()

    if not content:
        raise ValueError(
            f"Prompt 文件内容为空：{prompt_path}"
        )

    return content
