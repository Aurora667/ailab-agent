from schemas.modeling import ModelingRequest

from services.model_validation import validate_model_config


# ============================================================
# 1. 模拟数据集配置
# ============================================================

DEMO_DATASETS = {
    "classification": "iris_datasets.xlsx",
    "regression": "possum.xlsx",
    "unsupervised": "heart_failure_clinical.xlsx"
}


SUPPORTED_PREPROCESSING_METHODS = {
    "standardization": "标准化",
    "normalization": "归一化",
    "label_encoding": "标签编码",
    "missing_value_imputation": "缺失值填充"
}


# ============================================================
# 2. 模拟数据集检查
# ============================================================

def inspect_dataset(
    task_type: str,
    dataset_name: str | None = None
) -> dict:
    """模拟检查用户数据集或选择 Demo 数据集。"""

    if task_type not in DEMO_DATASETS:
        return {
            "status": "error",
            "message": f"不支持的任务类型：{task_type}"
        }

    # 用户没有指定数据集时，使用 Demo 数据集
    if not dataset_name:

        dataset_name = DEMO_DATASETS[task_type]

        source = "demo"

    else:

        source = "user"

    return {
        "status": "mock_completed",
        "execution_mode": "mock",
        "dataset_name": dataset_name,
        "source": source,
        "task_type": task_type,
        "verified": False,
        "message": (
            f"已模拟检查数据集 {dataset_name}，"
            "暂未实际读取文件或验证数据内容。"
        )
    }


# ============================================================
# 3. 模拟数据预处理
# ============================================================

def preprocess_data(
    dataset_name: str,
    methods: list[str]
) -> dict:
    """模拟执行指定的数据预处理操作。"""

    # 检查是否存在不支持的方法

    unsupported = [
        method
        for method in methods
        if method not in SUPPORTED_PREPROCESSING_METHODS
    ]

    if unsupported:
        return {
            "status": "error",
            "message": f"不支持的预处理方法：{unsupported}"
        }

    # 去除重复操作，同时保留原有顺序

    methods = list(dict.fromkeys(methods))

    # 无预处理需求

    if not methods:
        return {
            "status": "skipped",
            "execution_mode": "mock",
            "dataset_name": dataset_name,
            "methods": [],
            "message": "未指定预处理操作。"
        }

    method_names = [
        SUPPORTED_PREPROCESSING_METHODS[method]
        for method in methods
    ]

    return {
        "status": "mock_completed",
        "execution_mode": "mock",
        "dataset_name": dataset_name,
        "methods": methods,
        "method_names": method_names,
        "message": (
            f"已模拟执行：{'、'.join(method_names)}。"
            "未实际修改数据集。"
        )
    }


# ============================================================
# 4. 模拟模型训练
# ============================================================

def train_model(
    request: ModelingRequest,
    dataset_name: str | None = None
) -> dict:
    """校验建模配置，并模拟执行模型训练。"""

    # 即使 Agent 已经执行过参数校验，
    # 训练入口仍然需要再次检查。

    validation = validate_model_config(request)

    if not validation.valid:

        return {
            "status": "validation_failed",
            "execution_mode": "mock",
            "message": "参数校验失败，未执行模型训练。",
            "validation": validation.model_dump(mode="json")
        }

    # 确定本次任务的数据集名称

    dataset = inspect_dataset(
        task_type=request.task_type,
        dataset_name=dataset_name
    )

    if dataset["status"] == "error":
        return dataset

    # 此处后续替换为真实机器学习训练逻辑

    return {
        "status": "mock_completed",
        "execution_mode": "mock",
        "model_id": validation.model_id,
        "task_type": validation.task_type,
        "dataset_name": dataset["dataset_name"],
        "dataset_verified": False,
        "parameters": validation.parameters,
        "metrics": None,
        "artifacts": [],
        "message": (
            f"已完成 {validation.model_id} 的模拟建模任务。"
            "参数校验通过，但未执行真实模型训练。"
        )
    }