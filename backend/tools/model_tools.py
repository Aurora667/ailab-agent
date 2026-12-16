from langchain.tools import tool

from services import model_registry


@tool
def list_models(task_type: str | None = None) -> dict:
    """
    查询当前平台支持的机器学习模型。

    Args:
        task_type: 任务类型，可选 classification、regression、
                   unsupervised。不指定时返回全部模型。
    """

    try:
        return {
            "status": "ok",
            "models": model_registry.list_models(task_type)
        }

    except ValueError as e:
        return {
            "status": "error",
            "message": str(e)
        }


@tool
def get_model_parameters(
    model_name: str,
    task_type: str
) -> dict:
    """
    查询指定模型的完整参数规范，包括公共参数、私有参数、
    默认值、允许范围、枚举选项和参数依赖关系。

    Args:
        model_name: 模型名称或别名，例如 SVM、RF、XGBoost。
        task_type: classification、regression 或 unsupervised。
    """

    try:
        return {
            "status": "ok",
            "schema": model_registry.get_model_schema(
                model_name,
                task_type
            )
        }

    except ValueError as e:
        return {
            "status": "error",
            "message": str(e)
        }


@tool
def get_default_parameters(
    model_name: str,
    task_type: str
) -> dict:
    """
    获取指定模型的默认建模参数，包含已处理的参数依赖关系。

    Args:
        model_name: 模型名称或别名。
        task_type: classification、regression 或 unsupervised。
    """

    try:
        return {
            "status": "ok",
            "parameters": model_registry.get_default_parameters(
                model_name,
                task_type
            )
        }

    except ValueError as e:
        return {
            "status": "error",
            "message": str(e)
        }


@tool
def get_model_link(model_name: str) -> dict:
    """
    查询指定机器学习模型在原平台中的工具链接。

    Args:
        model_name: 模型名称或别名。
    """

    try:
        return {
            "status": "ok",
            "url": model_registry.get_model_link(
                model_name
            )
        }

    except ValueError as e:
        return {
            "status": "error",
            "message": str(e)
        }