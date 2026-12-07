"""
Phase 3 Task 4 — Mock AI Classifier Provider

用于测试的 Mock Provider，不依赖任何外部 API。

支持模拟：
1. 返回固定合法分类
2. 返回指定分类结果
3. 模拟低置信度
4. 模拟未知分类
5. 模拟非法 subcategory
6. 模拟非法 role
7. 模拟超时
8. 模拟 Provider 异常
9. 模拟响应 asset_id 不一致
10. 模拟响应 request_id 不一致
11. 模拟空 evidence
12. 模拟缺失字段

Mock Provider 不得把自己伪装成 NVIDIA、OpenAI 等真实 Provider。
"""

import time
from typing import Optional

from .base import AIClassifierProvider
from .exceptions import ProviderExecutionError, ProviderTimeoutError
from .models import (
    AIClassificationRequest,
    AIClassificationResponse,
    ClassificationEvidence,
)


MOCK_PROVIDER_NAME = "mock"
MOCK_MODEL_NAME = "mock-model-v1"


class MockAIClassifierProvider(AIClassifierProvider):
    """
    Mock AI 分类器 Provider。

    用法：
        # 默认返回合法分类
        provider = MockAIClassifierProvider()

        # 自定义返回结果
        provider = MockAIClassifierProvider(response=custom_response)

        # 模拟异常
        provider = MockAIClassifierProvider(error=ProviderExecutionError("test"))

        # 模拟超时
        provider = MockAIClassifierProvider(
            error=ProviderTimeoutError("timeout"),
            delay_seconds=5,
        )
    """

    def __init__(
        self,
        response: Optional[AIClassificationResponse] = None,
        error: Optional[Exception] = None,
        delay_seconds: float = 0,
    ):
        self._response = response
        self._error = error
        self._delay_seconds = delay_seconds
        self._call_count = 0

    @property
    def provider_name(self) -> str:
        return MOCK_PROVIDER_NAME

    def classify(
        self,
        request: AIClassificationRequest,
    ) -> AIClassificationResponse:
        """
        返回预设的分类结果或抛出预设的异常。

        如果设置了 delay_seconds，会先等待指定时间。
        如果设置了 error，会抛出该异常。
        否则返回预设的 response（如果没有预设，返回默认合法分类）。
        """
        self._call_count += 1

        if self._delay_seconds > 0:
            time.sleep(self._delay_seconds)

        if self._error is not None:
            raise self._error

        if self._response is not None:
            return self._response

        # 默认返回合法分类结果
        return self._create_default_response(request)

    def health_check(self) -> bool:
        """Mock Provider 始终可用（除非设置了 error）"""
        return self._error is None or isinstance(
            self._error, ProviderExecutionError
        )

    def get_capabilities(self) -> dict:
        """返回 Mock Provider 能力描述"""
        return {
            "provider_name": MOCK_PROVIDER_NAME,
            "model_name": MOCK_MODEL_NAME,
            "supported_features": ["text_classification"],
            "supports_images": False,
            "max_image_inputs": 0,
        }

    @property
    def call_count(self) -> int:
        """返回 classify 被调用的次数"""
        return self._call_count

    @staticmethod
    def _create_default_response(
        request: AIClassificationRequest,
    ) -> AIClassificationResponse:
        """创建默认的合法分类响应"""
        return AIClassificationResponse(
            request_id=request.request_id,
            asset_id=request.asset_id,
            provider_name=MOCK_PROVIDER_NAME,
            model_name=MOCK_MODEL_NAME,
            model_version="1.0",
            taxonomy_version=request.taxonomy_version,
            category="architecture",
            subcategory="wall",
            role="structural_wall_segment",
            facade_orientation="unknown",
            confidence=0.85,
            tags=("wall",),
            description="Mock classification: architecture.wall",
            reasoning_summary="Mock provider default response",
            evidence=(
                ClassificationEvidence(
                    evidence_type="node_name",
                    source="mock_provider",
                    observation="Mock evidence for testing",
                    supports="architecture.wall",
                    confidence=0.85,
                ),
            ),
            needs_review=False,
            warnings=(),
            response_metadata={"mock": True},
        )

    @staticmethod
    def create_response(
        request: AIClassificationRequest,
        category: str = "architecture",
        subcategory: str = "wall",
        role: str = "structural_wall_segment",
        confidence: float = 0.85,
        needs_review: bool = False,
        tags: Optional[tuple] = None,
        evidence: Optional[tuple] = None,
        warnings: Optional[tuple] = None,
        provider_name: Optional[str] = None,
        model_name: Optional[str] = None,
        request_id: Optional[str] = None,
        asset_id: Optional[str] = None,
    ) -> AIClassificationResponse:
        """
        工具方法：创建自定义的 AIClassificationResponse。

        可用于构造特定的测试场景（如错误的 request_id/asset_id）。
        """
        if tags is None:
            tags = ()
        if evidence is None:
            evidence = (
                ClassificationEvidence(
                    evidence_type="node_name",
                    source="mock_provider",
                    observation="Mock evidence",
                    supports=f"{category}.{subcategory}",
                    confidence=confidence,
                ),
            )
        if warnings is None:
            warnings = ()

        return AIClassificationResponse(
            request_id=request_id or request.request_id,
            asset_id=asset_id or request.asset_id,
            provider_name=provider_name or MOCK_PROVIDER_NAME,
            model_name=model_name or MOCK_MODEL_NAME,
            model_version="1.0",
            taxonomy_version=request.taxonomy_version,
            category=category,
            subcategory=subcategory,
            role=role,
            facade_orientation="unknown",
            confidence=confidence,
            tags=tags,
            description=f"Mock classification: {category}.{subcategory}",
            reasoning_summary="Mock provider response",
            evidence=evidence,
            needs_review=needs_review,
            warnings=warnings,
            response_metadata={"mock": True},
        )
