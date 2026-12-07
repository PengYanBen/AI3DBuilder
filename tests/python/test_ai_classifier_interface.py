"""
Phase 3 Task 4 — AI Provider Interface Tests

测试 AIClassifierProvider 抽象接口。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from ai.base import AIClassifierProvider
from ai.models import AIClassificationRequest, AIClassificationResponse
from ai.exceptions import AIClassifierError


class TestProviderInterface(unittest.TestCase):
    """Provider 接口验证"""

    def test_correct_provider_implementation(self):
        """正确实现接口的 Provider"""
        class ValidProvider(AIClassifierProvider):
            @property
            def provider_name(self):
                return "valid"

            def classify(self, request):
                return AIClassificationResponse(
                    request_id=request.request_id,
                    asset_id=request.asset_id,
                    provider_name="valid",
                    model_name="model",
                    model_version="1.0",
                    taxonomy_version=request.taxonomy_version,
                    category="other", subcategory="unknown",
                    role="none", facade_orientation="unknown",
                    confidence=0.0,
                )

            def health_check(self):
                return True

            def get_capabilities(self):
                return {"provider_name": "valid"}

        p = ValidProvider()
        self.assertEqual(p.provider_name, "valid")
        self.assertTrue(p.health_check())

    def test_missing_classify_method(self):
        """缺少 classify 方法的 Provider 不能实例化"""
        class InvalidProvider(AIClassifierProvider):
            @property
            def provider_name(self):
                return "invalid"

            def health_check(self):
                return True

            def get_capabilities(self):
                return {}

        with self.assertRaises(TypeError):
            InvalidProvider()

    def test_missing_health_check_method(self):
        """缺少 health_check 方法的 Provider 不能实例化"""
        class InvalidProvider(AIClassifierProvider):
            @property
            def provider_name(self):
                return "invalid"

            def classify(self, request):
                pass

            def get_capabilities(self):
                return {}

        with self.assertRaises(TypeError):
            InvalidProvider()

    def test_provider_returns_wrong_type(self):
        """Provider 返回错误数据类型"""
        class BadProvider(AIClassifierProvider):
            @property
            def provider_name(self):
                return "bad"

            def classify(self, request):
                return "not a response"  # wrong type

            def health_check(self):
                return True

            def get_capabilities(self):
                return {}

        p = BadProvider()
        req = AIClassificationRequest.create(
            asset_id="a", asset_key="k", taxonomy_version="1.0",
            asset_name="test.glb", source_format=".glb",
        )
        result = p.classify(req)
        self.assertNotIsInstance(result, AIClassificationResponse)

    def test_provider_does_not_write_database(self):
        """Provider 不允许直接写数据库 — 通过设计保证，接口不提供 DB 访问"""
        # AIClassifierProvider 接口中没有数据库相关方法
        # Provider 只接收 Request，返回 Response，无法访问 DB
        import inspect
        methods = [m for m in dir(AIClassifierProvider) if not m.startswith("_")]
        self.assertNotIn("save", methods)
        self.assertNotIn("write", methods)
        self.assertNotIn("update_manifest", methods)
        self.assertIn("classify", methods)
        self.assertIn("health_check", methods)
        self.assertIn("get_capabilities", methods)


if __name__ == "__main__":
    unittest.main()
