"""
Phase 3 Task 4 — Provider Registry

管理 AI Classifier Provider 的注册、获取和查询。

要求：
- provider_name 唯一
- 重复注册默认报错
- 不允许静默覆盖
- 注册时检查接口类型
- 不要在模块 import 时自动连接外部服务
"""

from typing import Dict, List

from .base import AIClassifierProvider
from .exceptions import AIClassifierError


class ProviderRegistry:
    """
    Provider 注册表。

    用法：
        registry = ProviderRegistry()
        registry.register(MockAIClassifierProvider())
        provider = registry.get("mock")
    """

    def __init__(self):
        self._providers: Dict[str, AIClassifierProvider] = {}

    def register(self, provider: AIClassifierProvider) -> None:
        """
        注册一个 Provider。

        Args:
            provider: 实现 AIClassifierProvider 接口的对象

        Raises:
            AIClassifierError: provider 不是 AIClassifierProvider 实例
            AIClassifierError: provider_name 已存在（重复注册）
        """
        if not isinstance(provider, AIClassifierProvider):
            raise AIClassifierError(
                f"Object {provider!r} is not an AIClassifierProvider instance"
            )

        name = provider.provider_name
        if name in self._providers:
            raise AIClassifierError(
                f"Provider '{name}' is already registered. "
                f"Use unregister() first if you need to replace it."
            )

        self._providers[name] = provider

    def get(self, provider_name: str) -> AIClassifierProvider:
        """
        获取已注册的 Provider。

        Args:
            provider_name: Provider 名称

        Raises:
            AIClassifierError: Provider 未注册
        """
        if provider_name not in self._providers:
            raise AIClassifierError(
                f"Provider '{provider_name}' not found. "
                f"Available: {self.list_providers()}"
            )
        return self._providers[provider_name]

    def unregister(self, provider_name: str) -> None:
        """
        移除已注册的 Provider。

        Args:
            provider_name: Provider 名称

        Raises:
            AIClassifierError: Provider 未注册
        """
        if provider_name not in self._providers:
            raise AIClassifierError(
                f"Provider '{provider_name}' not found. "
                f"Available: {self.list_providers()}"
            )
        del self._providers[provider_name]

    def list_providers(self) -> List[str]:
        """返回所有已注册 Provider 的名称列表"""
        return sorted(list(self._providers.keys()))

    def has_provider(self, provider_name: str) -> bool:
        """检查指定 Provider 是否已注册"""
        return provider_name in self._providers
