from decimal import Decimal

from schemas.modeling import (
    ModelingRequest,
    ValidationIssue,
    ValidationResult
)

from services.model_registry import get_model_schema


# ============================================================
# 1. 判断是否为数值类型
# ============================================================

def is_number(value) -> bool:
    """判断是否为有限数值，排除布尔值。"""

    if type(value) not in (int, float):
        return False

    return Decimal(str(value)).is_finite()


# ============================================================
# 2. 判断枚举值是否合法
# ============================================================

def is_allowed_option(value, options: list) -> bool:
    """检查枚举值，避免 True 被误认为数字 1。"""

    for option in options:

        if is_number(value) and is_number(option):
            if value == option:
                return True

        elif type(value) is type(option):
            if value == option:
                return True

    return False


# ============================================================
# 3. 单个参数的合法性检查
# ============================================================

def validate_parameter(
    name: str,
    value,
    rule: dict
) -> str | None:
    """
    检查单个参数。

    合法时返回 None。
    不合法时返回错误说明。
    """

    param_type = rule["type"]

    # ---------- 整数 ----------

    if param_type == "int":

        if type(value) is not int:
            return f"{name} 必须为整数"

    # ---------- 浮点数 ----------

    elif param_type == "float":

        if not is_number(value):
            return f"{name} 必须为有限数值"

    # ---------- 字符串 ----------

    elif param_type == "str":

        if not isinstance(value, str):
            return f"{name} 必须为字符串"

        if not value.strip():
            return f"{name} 不能为空"

    # ---------- 枚举 ----------

    elif param_type == "enum":

        options = rule["options"]

        if not is_allowed_option(value, options):
            return f"{name} 的允许取值为 {options}"

    # ---------- 枚举或浮点数 ----------

    elif param_type == "enum_or_float":

        options = rule["options"]

        if is_allowed_option(value, options):
            return None

        if not is_number(value):
            return (
                f"{name} 必须为数值，"
                f"或者以下选项之一：{options}"
            )

    else:
        return f"{name} 使用了未知参数类型：{param_type}"

    # ---------- 数值范围及精度 ----------

    if is_number(value):

        number = Decimal(str(value))

        if "min" in rule:
            if number < Decimal(str(rule["min"])):
                return (
                    f"{name} 不能小于 {rule['min']}"
                )

        if "max" in rule:
            if number > Decimal(str(rule["max"])):
                return (
                    f"{name} 不能大于 {rule['max']}"
                )

        if "precision" in rule:

            decimal_places = max(
                0,
                -number.normalize().as_tuple().exponent
            )

            if decimal_places > rule["precision"]:
                return (
                    f"{name} 最多允许 "
                    f"{rule['precision']} 位小数"
                )

    return None


# ============================================================
# 4. 判断参数是否生效
# ============================================================

def is_parameter_active(
    rule: dict,
    parameters: dict
) -> bool:
    """根据 active_when 判断当前参数是否有效。"""

    conditions = rule.get("active_when")

    if not conditions:
        return True

    return all(
        is_allowed_option(
            parameters.get(key),
            allowed_values
        )
        for key, allowed_values in conditions.items()
    )


# ============================================================
# 5. 完整建模配置校验
# ============================================================

def validate_model_config(
    request: ModelingRequest
) -> ValidationResult:
    """生成并校验完整的建模参数配置。"""

    errors = []

    # ---------- 5.1 获取模型参数规范 ----------

    try:

        schema = get_model_schema(
            request.model_name,
            request.task_type
        )

    except ValueError as e:

        return ValidationResult(
            valid=False,
            task_type=request.task_type,
            errors=[
                ValidationIssue(
                    code="MODEL_NOT_SUPPORTED",
                    parameter="model_name",
                    value=request.model_name,
                    message=str(e)
                )
            ]
        )

    model_id = schema["model_id"]

    specifications = schema["parameters"]

    user_parameters = request.parameters

    # ---------- 5.2 检查未知参数 ----------

    for name, value in user_parameters.items():

        if name not in specifications:

            errors.append(
                ValidationIssue(
                    code="UNKNOWN_PARAMETER",
                    parameter=name,
                    value=value,
                    message=f"模型不支持参数：{name}"
                )
            )

    # ---------- 5.3 获取原始默认值 ----------

    parameters = {
        name: rule["default"]
        for name, rule in specifications.items()
    }

    # ---------- 5.4 合并用户指定参数 ----------

    for name, value in user_parameters.items():

        if name in specifications:
            parameters[name] = value

    # ---------- 5.5 处理参数依赖关系 ----------

    inactive_parameters = set()

    for name, rule in specifications.items():

        if not is_parameter_active(rule, parameters):

            inactive_parameters.add(name)

            inactive_value = rule.get("inactive_value")

            # 用户主动指定了当前不生效的参数

            if (
                name in user_parameters
                and user_parameters[name] != inactive_value
            ):

                errors.append(
                    ValidationIssue(
                        code="INACTIVE_PARAMETER",
                        parameter=name,
                        value=user_parameters[name],
                        message=(
                            f"{name} 在当前配置下不生效，"
                            f"生效条件：{rule['active_when']}"
                        )
                    )
                )

            parameters[name] = inactive_value

    # ---------- 5.6 检查参数类型、范围和精度 ----------

    for name, rule in specifications.items():

        if name in inactive_parameters:
            continue

        value = parameters[name]

        error = validate_parameter(
            name,
            value,
            rule
        )

        if error is not None:

            errors.append(
                ValidationIssue(
                    code="INVALID_PARAMETER",
                    parameter=name,
                    value=value,
                    message=error
                )
            )

    # ---------- 5.7 检查优化方式是否已实现 ----------

    optimization_method = parameters.get(
        "optimization_method"
    )

    supported_methods = schema[
        "supported_optimization_methods"
    ]

    if (
        optimization_method is not None
        and optimization_method not in supported_methods
    ):

        errors.append(
            ValidationIssue(
                code="UNSUPPORTED_OPTIMIZATION",
                parameter="optimization_method",
                value=optimization_method,
                message=(
                    f"当前版本暂不支持 {optimization_method}，"
                    f"支持的方式为 {supported_methods}"
                )
            )
        )

    # ---------- 5.8 返回校验结果 ----------

    return ValidationResult(
        valid=not errors,
        model_id=model_id,
        task_type=request.task_type,
        parameters=parameters if not errors else None,
        errors=errors
    )