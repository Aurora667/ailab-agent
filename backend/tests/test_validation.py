import unittest

from schemas.modeling import ModelingRequest

from services.model_validation import validate_model_config


class TestModelValidation(unittest.TestCase):

    def validate(
        self,
        parameters=None,
        model_name="SVM",
        task_type="classification"
    ):

        request = ModelingRequest(
            model_name=model_name,
            task_type=task_type,
            parameters=(
                parameters if parameters is not None else {}
            )
        )

        return validate_model_config(request)

    # 1. 默认参数

    def test_default_parameters(self):

        result = self.validate()

        self.assertTrue(result.valid)

        self.assertEqual(
            result.parameters["random_state"], 42
        )

        self.assertIsNone(
            result.parameters["degree"]
        )

    # 2. 用户参数覆盖默认参数

    def test_user_parameters(self):

        result = self.validate({
            "C": 10,
            "random_state": 66
        })

        self.assertTrue(result.valid)

        self.assertEqual(result.parameters["C"], 10)

        self.assertEqual(
            result.parameters["random_state"], 66
        )

    # 3. 参数越界

    def test_invalid_range(self):

        result = self.validate({"C": 10000})

        self.assertFalse(result.valid)

        self.assertIsNone(result.parameters)

        self.assertEqual(
            result.errors[0].parameter, "C"
        )

    # 4. 参数类型错误

    def test_invalid_type(self):

        result = self.validate({
            "random_state": "66"
        })

        self.assertFalse(result.valid)

    # 5. 未知参数

    def test_unknown_parameter(self):

        result = self.validate({
            "unknown_param": 123
        })

        self.assertFalse(result.valid)

        self.assertEqual(
            result.errors[0].code,
            "UNKNOWN_PARAMETER"
        )

    # 6. 参数依赖关系重新生效

    def test_poly_kernel(self):

        result = self.validate({
            "kernel": "poly"
        })

        self.assertTrue(result.valid)

        self.assertEqual(
            result.parameters["degree"], 3
        )

    # 7. 参数依赖冲突

    def test_inactive_parameter(self):

        result = self.validate({
            "kernel": "linear",
            "degree": 4
        })

        self.assertFalse(result.valid)

        self.assertEqual(
            result.errors[0].code,
            "INACTIVE_PARAMETER"
        )

    # 8. 暂不支持的优化方式

    def test_unsupported_optimization(self):

        result = self.validate({
            "optimization_method": "grid_search"
        })

        self.assertFalse(result.valid)

        self.assertEqual(
            result.errors[0].code,
            "UNSUPPORTED_OPTIMIZATION"
        )

    # 9. 不支持的模型

    def test_unsupported_model(self):

        result = self.validate(
            model_name="KNN"
        )

        self.assertFalse(result.valid)

    # 10. 其他模型复用相同校验器

    def test_other_models(self):

        for model in ["RF", "XGBoost"]:

            for task in [
                "classification",
                "regression"
            ]:

                with self.subTest(
                    model=model,
                    task=task
                ):

                    result = self.validate(
                        model_name=model,
                        task_type=task
                    )

                    self.assertTrue(result.valid)

    # 11. 留一交叉验证

    def test_leave_one_out(self):

        result = self.validate({
            "cv_method": "LeaveOneOut"
        })

        self.assertTrue(result.valid)

        self.assertIsNone(
            result.parameters["cv"]
        )

    # 12. 数值精度

    def test_precision(self):

        result = self.validate({
            "C": 1.123456
        })

        self.assertFalse(result.valid)

    # 13. 布尔值不能作为整数

    def test_boolean_as_integer(self):

        result = self.validate({
            "random_state": True
        })

        self.assertFalse(result.valid)


if __name__ == "__main__":
    unittest.main()