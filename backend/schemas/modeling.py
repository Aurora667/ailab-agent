from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


# ============================================================
# 1. 任务类型
# ============================================================

TaskType = Literal[
    "classification",
    "regression",
    "unsupervised"
]


# ============================================================
# 2. 用户建模请求
# ============================================================

class ModelingRequest(BaseModel):
    """Agent 提取出的结构化建模请求。"""

    model_config = ConfigDict(
        extra="forbid",
        strict=True
    )

    model_name: str = Field(
        min_length=1,
        description="模型名称或别名"
    )

    task_type: TaskType = Field(
        description="机器学习任务类型"
    )

    parameters: dict[str, Any] = Field(
        default_factory=dict,
        description="用户明确指定的建模参数"
    )


# ============================================================
# 3. 参数校验错误
# ============================================================

class ValidationIssue(BaseModel):
    """单个参数校验错误。"""

    code: str

    parameter: str | None = None

    value: Any = None

    message: str


# ============================================================
# 4. 建模配置校验结果
# ============================================================

class ValidationResult(BaseModel):
    """完整建模配置的校验结果。"""

    valid: bool

    model_id: str | None = None

    task_type: TaskType

    parameters: dict[str, Any] | None = None

    errors: list[ValidationIssue] = Field(
        default_factory=list
    )