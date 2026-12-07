"""
Phase 3 Task 4 — AI Classifier Service Tests
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from ai.classifier_service import AIClassifierService
from ai.provider_registry import ProviderRegistry
from ai.result_validator import AIResultValidator
from ai.mock_provider import MockAIClassifierProvider, MOCK_PROVIDER_NAME
from ai.models import (
    AIClassificationRequest,
    AIClassificationResponse,
    ClassificationEvidence,
)
from ai.exceptions import (
    ProviderNotFoundError,
    ProviderExecutionError,
    ProviderTimeoutError,
    AIResponseValidationError,
)
from classification_taxonomy import ClassificationTaxonomy


TAXONOMY_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..",
    "schemas", "classification_taxonomy_v1_data.json"
)


def make_request(asset_id="asset_001"):
    return AIClassificationRequest.create(
        asset_id=asset_id, asset_key="key_abc",
        taxonomy_version="1.0", asset_name="test.glb",
        source_format=".glb",
    )


class TestClassifierService(unittest.TestCase):

    def setUp(self):
        self.taxonomy = ClassificationTaxonomy(TAXONOMY_PATH)
        self.taxonomy.load()
        self.validator = AIResultValidator(self.taxonomy)
        self.registry = ProviderRegistry()

    def _make_service(self, provider=None, **kwargs):
        if provider is not None:
            self.registry.register(provider)
        return AIClassifierService(
            self.registry, self.validator,
            default_provider=MOCK_PROVIDER_NAME,
            **kwargs,
        )

    def test_default_provider(self):
        """使用默认 Provider"""
        provider = MockAIClassifierProvider()
        service = self._make_service(provider)
        req = make_request()
        result = service.classify(req)
        self.assertEqual(result.category, "architecture")
        self.assertEqual(result.provider_name, MOCK_PROVIDER_NAME)

    def test_specified_provider(self):
        """指定 Provider"""
        provider = MockAIClassifierProvider()
        service = self._make_service(provider)
        req = make_request()
        result = service.classify(req, provider_name=MOCK_PROVIDER_NAME)
        self.assertEqual(result.category, "architecture")

    def test_provider_not_found(self):
        """Provider 不存在"""
        service = AIClassifierService(self.registry, self.validator)
        req = make_request()
        with self.assertRaises(ProviderNotFoundError):
            service.classify(req, provider_name="nonexistent")

    def test_provider_raises_exception(self):
        """Provider 抛出异常"""
        provider = MockAIClassifierProvider(
            error=ProviderExecutionError("test error")
        )
        service = self._make_service(provider)
        req = make_request()
        with self.assertRaises(ProviderExecutionError):
            service.classify(req)

    def test_provider_timeout(self):
        """Provider 超时"""
        provider = MockAIClassifierProvider(
            delay_seconds=2,
        )
        service = self._make_service(provider, timeout_seconds=0.5)
        req = make_request()
        with self.assertRaises(ProviderTimeoutError):
            service.classify(req)

    def test_provider_returns_invalid_structure(self):
        """Provider 返回错误结构（request_id 不匹配）"""
        req = make_request()
        bad_response = AIClassificationResponse(
            request_id="wrong-id",
            asset_id=req.asset_id,
            provider_name="mock",
            model_name="mock-v1",
            model_version="1.0",
            taxonomy_version="1.0",
            category="architecture",
            subcategory="wall",
            role="none",
            facade_orientation="unknown",
            confidence=0.8,
        )
        provider = MockAIClassifierProvider(response=bad_response)
        service = self._make_service(provider)
        with self.assertRaises(AIResponseValidationError):
            service.classify(req)

    def test_validator_rejects_invalid_result(self):
        """Validator 拒绝非法结果"""
        req = make_request()
        bad_response = AIClassificationResponse(
            request_id=req.request_id,
            asset_id=req.asset_id,
            provider_name="mock",
            model_name="mock-v1",
            model_version="1.0",
            taxonomy_version="1.0",
            category="spaceship",  # invalid
            subcategory="wall",
            role="none",
            facade_orientation="unknown",
            confidence=0.8,
        )
        provider = MockAIClassifierProvider(response=bad_response)
        service = self._make_service(provider)
        with self.assertRaises(AIResponseValidationError):
            service.classify(req)

    def test_ai_matches_deterministic(self):
        """AI 与规则分类一致"""
        req = AIClassificationRequest.create(
            asset_id="a1", asset_key="k1",
            taxonomy_version="1.0", asset_name="Wall.glb",
            source_format=".glb",
            deterministic_result={
                "category": "architecture",
                "subcategory": "wall",
            },
        )
        provider = MockAIClassifierProvider()
        service = self._make_service(provider)
        result = service.classify(req)
        self.assertFalse(result.conflicts_with_deterministic)

    def test_ai_conflicts_with_deterministic(self):
        """AI 与规则分类冲突"""
        req = AIClassificationRequest.create(
            asset_id="a1", asset_key="k1",
            taxonomy_version="1.0", asset_name="Wall.glb",
            source_format=".glb",
            deterministic_result={
                "category": "nature",
                "subcategory": "tree",
            },
        )
        provider = MockAIClassifierProvider()
        service = self._make_service(provider)
        result = service.classify(req)
        self.assertTrue(result.conflicts_with_deterministic)
        self.assertTrue(result.needs_review)

    def test_does_not_write_manifest(self):
        """不写 Manifest — Service 接口不提供任何写入方法"""
        import inspect
        methods = [m for m in dir(AIClassifierService) if not m.startswith("_")]
        self.assertNotIn("save_manifest", methods)
        self.assertNotIn("write_manifest", methods)
        self.assertNotIn("update_manifest", methods)

    def test_does_not_write_sqlite(self):
        """不写 SQLite — Service 接口不提供任何数据库方法"""
        import inspect
        methods = [m for m in dir(AIClassifierService) if not m.startswith("_")]
        self.assertNotIn("save_to_db", methods)
        self.assertNotIn("write_to_db", methods)
        self.assertNotIn("update_db", methods)

    def test_error_propagation(self):
        """错误能够正确传播"""
        provider = MockAIClassifierProvider(
            error=ProviderExecutionError("propagated error")
        )
        service = self._make_service(provider)
        req = make_request()
        with self.assertRaises(ProviderExecutionError) as ctx:
            service.classify(req)
        self.assertIn("propagated error", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
