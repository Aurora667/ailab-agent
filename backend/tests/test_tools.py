import unittest

from tools.model_tools import (
    list_models,
    get_model_parameters,
    get_default_parameters,
    get_model_link
)

from tools.data_tools import (
    inspect_dataset,
    preprocess_data
)

from tools.validation_tools import validate_config

from tools.training_tools import train_model


class TestTools(unittest.TestCase):

    def test_list_models(self):

        result = list_models.invoke({})

        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(result["models"]), 3)

    def test_get_model_parameters(self):

        result = get_model_parameters.invoke({
            "model_name": "SVM",
            "task_type": "classification"
        })

        self.assertEqual(result["status"], "ok")

        self.assertIn(
            "C",
            result["schema"]["parameters"]
        )

    def test_get_default_parameters(self):

        result = get_default_parameters.invoke({
            "model_name": "SVM",
            "task_type": "classification"
        })

        self.assertEqual(result["status"], "ok")

        self.assertIsNone(
            result["parameters"]["degree"]
        )

    def test_get_model_link(self):

        result = get_model_link.invoke({
            "model_name": "RF"
        })

        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["url"].startswith("https://"))

    def test_inspect_dataset(self):

        result = inspect_dataset.invoke({
            "task_type": "classification"
        })

        self.assertEqual(result["status"], "mock_completed")

        self.assertEqual(
            result["dataset_name"],
            "iris_datasets.xlsx"
        )

    def test_preprocess_data(self):

        result = preprocess_data.invoke({
            "dataset_name": "iris_datasets.xlsx",
            "methods": ["standardization"]
        })

        self.assertEqual(
            result["status"],
            "mock_completed"
        )

    def test_validate_config(self):

        result = validate_config.invoke({
            "model_name": "SVM",
            "task_type": "classification",
            "parameters": {
                "C": 10,
                "kernel": "poly"
            }
        })

        self.assertTrue(result["valid"])

        self.assertEqual(
            result["parameters"]["degree"], 3
        )

    def test_train_model(self):

        result = train_model.invoke({
            "model_name": "SVM",
            "task_type": "classification",
            "parameters": {
                "C": 10,
                "random_state": 66
            }
        })

        self.assertEqual(
            result["status"],
            "mock_completed"
        )

        self.assertIsNone(result["metrics"])

    def test_unsupported_model(self):

        result = get_model_parameters.invoke({
            "model_name": "KNN",
            "task_type": "classification"
        })

        self.assertEqual(result["status"], "error")

    def test_invalid_training(self):

        result = train_model.invoke({
            "model_name": "SVM",
            "task_type": "classification",
            "parameters": {
                "C": 10000
            }
        })

        self.assertEqual(
            result["status"],
            "validation_failed"
        )

    def test_invalid_request(self):

        result = validate_config.invoke({
            "model_name": "SVM",
            "task_type": "unknown_task"
        })

        self.assertFalse(result["valid"])

        self.assertEqual(
            result["errors"][0]["code"],
            "INVALID_REQUEST"
        )


if __name__ == "__main__":
    unittest.main()