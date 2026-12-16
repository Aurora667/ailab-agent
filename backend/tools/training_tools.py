from typing import Any

from langchain.tools import tool
from pydantic import ValidationError

from schemas.modeling import ModelingRequest

from services import mock_training


@tool
def train_model(
    model_name: str,
    task_type: str,
    parameters: dict[str, Any] | None = None,
    dataset_name: str | None = None
) -> dict:
    """
    提交机器学习模型的模拟训练任务。

    工具内部会强制执行完整参数校验。
    只有合法配置才会进入模拟训练阶段。

    当前版本不会运行真实机器学习算法，
    不会产生真实评估指标或模型文件。

    Args:
        model_name: 模型名称或别名。
        task_type: classification、regression 或 unsupervised。
        parameters: 用户明确指定的建模参数。
                    未指定的参数自动使用默认值。
        dataset_name: 数据集名称，未指定时使用 Demo 数据集。
    """

    try:
        request = ModelingRequest(
            model_name=model_name,
            task_type=task_type,
            parameters=parameters if parameters is not None else {}
        )

    except ValidationError as e:
        return {
            "status": "validation_failed",
            "execution_mode": "mock",
            "message": "建模请求格式错误，未执行训练。",
            "errors": [
                {
                    "code": "INVALID_REQUEST",
                    "message": str(e)
                }
            ]
        }

    return mock_training.train_model(
        request=request,
        dataset_name=dataset_name
    )