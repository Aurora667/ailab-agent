import json

from settings import KNOWLEDGE_DIR


# ============================================================
# 1. 加载知识库
# ============================================================

KNOWLEDGE_FILES = {
    "model_catalog.json",
    "classification.json",
    "regression.json",
    "unsupervised.json"
}


def load_knowledge(filename: str) -> dict:
    """读取指定的 JSON 知识库文件。"""

    if filename not in KNOWLEDGE_FILES:
        raise ValueError(f"不支持的知识库文件：{filename}")

    path = KNOWLEDGE_DIR / filename

    if not path.is_file():
        raise FileNotFoundError(f"知识库文件不存在：{path}")

    with path.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


# ============================================================
# 2. 查询模型列表
# ============================================================

def list_models(task_type: str | None = None) -> list[dict]:
    """查询全部模型，或者指定任务类型下的模型。"""

    catalog = load_knowledge("model_catalog.json")

    if task_type is not None:

        task_type = task_type.strip().lower()

        if task_type not in catalog["task_types"]:
            raise ValueError(f"未知任务类型：{task_type}")

    results = []

    for model_id, info in catalog["models"].items():

        if task_type is not None:
            if task_type not in info["task_types"]:
                continue

        results.append({
            "model_id": model_id,
            **info
        })

    return results


# ============================================================
# 3. 模型名称标准化
# ============================================================

def normalize_name(name: str) -> str:
    """统一模型名称的大小写、空格和分隔符。"""

    return (
        name.strip()
        .casefold()
        .replace(" ", "")
        .replace("_", "")
        .replace("-", "")
    )


def resolve_model_name(model_name: str) -> str:
    """将用户输入的模型名称或别名转换为标准模型 ID。"""

    catalog = load_knowledge("model_catalog.json")

    target = normalize_name(model_name)

    for model_id, info in catalog["models"].items():

        names = [
            model_id,
            info["name"],
            info["name_zh"],
            *info.get("aliases", [])
        ]

        if any(normalize_name(name) == target for name in names):
            return model_id

    raise ValueError(f"当前平台不支持模型：{model_name}")


# ============================================================
# 4. 获取模型完整参数规范
# ============================================================

def get_model_schema(model_name: str, task_type: str) -> dict:
    """合并任务公共参数与模型私有参数。"""

    catalog = load_knowledge("model_catalog.json")

    model_id = resolve_model_name(model_name)

    task_type = task_type.strip().lower()

    model_info = catalog["models"][model_id]

    if task_type not in model_info["task_types"]:
        raise ValueError(
            f"{model_id} 不支持 {task_type} 任务"
        )

    knowledge = load_knowledge(f"{task_type}.json")

    if model_id not in knowledge["models"]:
        raise ValueError(
            f"未找到 {model_id} 的 {task_type} 参数规范"
        )

    shared = knowledge["shared_parameters"]

    private = knowledge["models"][model_id]["parameters"]

    parameters = {
        **shared,
        **private
    }

    return {
        "model_id": model_id,
        "model_name": model_info["name"],
        "task_type": task_type,
        "execution_mode": catalog["execution_mode"],
        "supported_optimization_methods":
            catalog["supported_optimization_methods"],
        "parameters": parameters
    }


# ============================================================
# 5. 获取默认参数
# ============================================================

def get_default_parameters(
    model_name: str,
    task_type: str
) -> dict:
    """获取默认参数，并处理未生效的参数。"""

    schema = get_model_schema(model_name, task_type)

    specifications = schema["parameters"]

    defaults = {
        name: rule["default"]
        for name, rule in specifications.items()
    }

    for name, rule in specifications.items():

        conditions = rule.get("active_when")

        if not conditions:
            continue

        is_active = all(
            defaults.get(key) in allowed_values
            for key, allowed_values in conditions.items()
        )

        if not is_active:
            defaults[name] = rule.get("inactive_value")

    return defaults


# ============================================================
# 6. 查询模型链接
# ============================================================

def get_model_link(model_name: str) -> str:
    """获取模型的公开技术文档链接。"""

    catalog = load_knowledge("model_catalog.json")

    model_id = resolve_model_name(model_name)

    return catalog["models"][model_id]["url"]
