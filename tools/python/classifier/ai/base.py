"""
Phase 3 Task 4 — AI Classifier Provider Base

所有 AI Provider 必须实现的抽象接口。

设计要求：
- 所有 Provider 使用统一 Request 和 Response
- Provider 不允许直接操作数据库
- Provider 不允许修改 Manifest
- Provider 不允许自行绕过 Taxonomy
- Provider 不允许把异常吞掉后返回虚假成功
- Provider 必须标记真实 provider_name 和 model_name
- health_check 不得在未配置时假装模型可用
"""

from abc import ABC, abstractmethod
from typing import Dict

from .models import AIClassificationRequest, AIClassificationResponse


class AIClassifierProvider(ABC):
    """
    AI 分类器 Provider 抽象基类。

    所有 AI Provider（OpenAI、NVIDIA、Gemini、本地模型等）
    必须继承此类并实现所有抽象方法。
    """

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Provider 唯一标识名"""
        pass

    @abstractmethod
    def classify(
        self,
        request: AIClassificationRequest,
    ) -> AIClassificationResponse:
        """
        对请求进行分类，返回分类建议。

        Args:
            request: AI 分类请求

        Returns:
            AI 分类响应

        Raises:
            ProviderExecutionError: 执行过程中发生错误
            ProviderTimeoutError: 执行超时
        """
        pass

    @abstractmethod
    def health_check(self) -> bool:
        """
        检查 Provider 是否可用。

        Returns:
            True 如果 Provider 已配置且可用，False 否则
        """
        pass

    @abstractmethod
    def get_capabilities(self) -> Dict:
        """
        返回 Provider 能力描述。

        Returns:
            包含 provider_name, model_name, supported_features 等信息的字典
        """
        pass
