"""
Phase 3 Task 4 — Mock Provider Tests
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from ai.mock_provider import MockAIClassifierProvider, MOCK_PROVIDER_NAME, MOCK_MODEL_NAME
from ai.models import AIClassificationRequest, AIClassificationResponse, ClassificationEvidence
from ai.exceptions import ProviderExecutionError, ProviderTimeoutError


def make_request():
    return AIClassificationRequest.create(
        asset_id="asset_001", asset_key="key_abc",
        taxonomy_version="1.0", asset_name="test.glb",
        source_format=".glb",
    )


class TestMockProvider(unittest.TestCase):

    def test_fixed_result(self):
        """固定结果"""
        provider = MockAIClassifierProvider()
        req = make_request()
        resp = provider.classify(req)
        self.assertEqual(resp.category, "architecture")
        self.assertEqual(resp.subcategory, "wall")
        self.assertEqual(resp.provider_name, MOCK_PROVIDER_NAME)
        self.assertEqual(resp.model_name, MOCK_MODEL_NAME)

    def test_custom_result(self):
        """自定义结果"""
        req = make_request()
        custom = MockAIClassifierProvider.create_response(
            req, category="nature", subcategory="tree",
            confidence=0.7,
        )
        provider = MockAIClassifierProvider(response=custom)
        resp = provider.classify(req)
        self.assertEqual(resp.category, "nature")
        self.assertEqual(resp.subcategory, "tree")
        self.assertEqual(resp.confidence, 0.7)

    def test_simulate_timeout(self):
        """模拟超时"""
        provider = MockAIClassifierProvider(
            error=ProviderTimeoutError("simulated timeout"),
        )
        req = make_request()
        with self.assertRaises(ProviderTimeoutError):
            provider.classify(req)

    def test_simulate_provider_exception(self):
        """模拟 Provider 异常"""
        provider = MockAIClassifierProvider(
            error=ProviderExecutionError("simulated error"),
        )
        req = make_request()
        with self.assertRaises(ProviderExecutionError):
            provider.classify(req)

    def test_wrong_asset_id(self):
        """模拟错误 asset_id"""
        req = make_request()
        bad_resp = MockAIClassifierProvider.create_response(
            req, asset_id="wrong-asset",
        )
        provider = MockAIClassifierProvider(response=bad_resp)
        resp = provider.classify(req)
        self.assertNotEqual(resp.asset_id, req.asset_id)

    def test_wrong_request_id(self):
        """模拟错误 request_id"""
        req = make_request()
        bad_resp = MockAIClassifierProvider.create_response(
            req, request_id="wrong-req",
        )
        provider = MockAIClassifierProvider(response=bad_resp)
        resp = provider.classify(req)
        self.assertNotEqual(resp.request_id, req.request_id)

    def test_invalid_classification(self):
        """模拟非法分类"""
        req = make_request()
        bad_resp = MockAIClassifierProvider.create_response(
            req, category="spaceship", subcategory="ufo",
        )
        provider = MockAIClassifierProvider(response=bad_resp)
        resp = provider.classify(req)
        self.assertEqual(resp.category, "spaceship")

    def test_empty_evidence(self):
        """模拟空 evidence"""
        req = make_request()
        resp = MockAIClassifierProvider.create_response(
            req, evidence=(),
        )
        provider = MockAIClassifierProvider(response=resp)
        result = provider.classify(req)
        self.assertEqual(len(result.evidence), 0)

    def test_health_check_ok(self):
        """health_check 正常"""
        provider = MockAIClassifierProvider()
        self.assertTrue(provider.health_check())

    def test_health_check_with_error(self):
        """health_check 有错误时"""
        provider = MockAIClassifierProvider(
            error=ProviderTimeoutError("timeout"),
        )
        self.assertFalse(provider.health_check())

    def test_call_count(self):
        """调用计数"""
        provider = MockAIClassifierProvider()
        req = make_request()
        self.assertEqual(provider.call_count, 0)
        provider.classify(req)
        self.assertEqual(provider.call_count, 1)
        provider.classify(req)
        self.assertEqual(provider.call_count, 2)

    def test_get_capabilities(self):
        """能力描述"""
        provider = MockAIClassifierProvider()
        caps = provider.get_capabilities()
        self.assertEqual(caps["provider_name"], MOCK_PROVIDER_NAME)
        self.assertIn("supported_features", caps)


if __name__ == "__main__":
    unittest.main()
