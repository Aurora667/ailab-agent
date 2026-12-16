from langchain.tools import tool

from services import mock_training


@tool
def inspect_dataset(
    task_type: str,
    dataset_name: str | None = None
) -> dict:
    """
    模拟检查机器学习任务所使用的数据集。

    用户没有提供数据集时，自动选择对应任务的 Demo 数据集。
    当前工具不会实际读取文件或验证数据内容。

    Args:
        task_type: classification、regression 或 unsupervised。
        dataset_name: 用户提供的数据集名称，可不指定。
    """

    return mock_training.inspect_dataset(
        task_type=task_type,
        dataset_name=dataset_name
    )


@tool
def preprocess_data(
    dataset_name: str,
    methods: list[str]
) -> dict:
    """
    模拟执行数据预处理操作，不会实际修改数据文件。

    支持以下预处理方法：
    - standardization：标准化
    - normalization：归一化
    - label_encoding：标签编码
    - missing_value_imputation：缺失值填充

    Args:
        dataset_name: 需要处理的数据集名称。
        methods: 按执行顺序排列的预处理方法列表。
    """

    return mock_training.preprocess_data(
        dataset_name=dataset_name,
        methods=methods
    )