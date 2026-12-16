from typing import Any

from langchain.tools import tool
from pydantic import ValidationError

from schemas.modeling import ModelingRequest

from services.model_validation import validate_model_config


@tool
def validate_config(
    model_name: str,
    task_type: str,
    parameters: dict[str, Any] | None = None
) -> dict:
    """
    校验机器学习建模配置。

    自动填充未指定参数的默认值，并检查参数名称、类型、
    取值范围、数值精度、参数依赖关系和优化方式。

    校验失败时返回具体错误，不执行模型训练。

    Args:
        model_name: 模型名称或别名。
        task_type: classification、regression 或 unsupervised。
        parameters: 用户明确指定的参数字典。
                    未指定的参数由系统自动填充默认值。
    """

    try:
        request = ModelingRequest(
            model_name=model_name,
            task_type=task_type,
            parameters=parameters if parameters is not None else {}
        )

    except ValidationError as e:
        return {
            "valid": False,
            "parameters": None,
            "errors": [
                {
                    "code": "INVALID_REQUEST",
                    "message": str(e)
                }
            ]
        }

    result = validate_model_config(request)

    return result.model_dump(mode="json")