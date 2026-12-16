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
# 3. 模型配置
# ============================================================

MODEL_NAME = "deepseek-flash"

MODEL_TEMPERATURE = 0


def create_model():
    """创建项目统一使用的大语言模型。"""

    from langchain_deepseek import ChatDeepSeek

    return ChatDeepSeek(
        model=MODEL_NAME,
        temperature=MODEL_TEMPERATURE
    )


def create_observability():
    """初始化 Langfuse 客户端和回调处理器。"""

    from langfuse import get_client
    from langfuse.langchain import CallbackHandler

    langfuse = get_client()

    handler = CallbackHandler()

    return langfuse, handler


# ============================================================
# 5. Prompt 加载工具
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