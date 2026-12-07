"""
Phase 3 Task 4 — AI Classifier Service

统一调度入口，协调 Provider Registry、Validator 和 Request Builder。

执行流程：
1. 接收 Request
2. 根据 provider_name 获取 Provider
3. 执行 Provider.classify
4. 处理超时
5. 处理 Provider 异常
6. 验证 Response
7. 检查 AI 与 deterministic_result 是否冲突
8. 返回经过验证的结果
9. 不修改 Manifest 和 SQLite
"""

import threading
from typing import Optional

from .exceptions import (
    AIClassifierError,
    AIResponseValidationError,
    ProviderConfigurationError,
    ProviderExecutionError,
    ProviderNotFoundError,
    ProviderTimeoutError,
)
from .models import (
    AIClassificationRequest,
    AIClassificationResponse,
    ValidatedAIClassificationResult,
)
from .provider_registry import ProviderRegistry
from .result_validator import AIResultValidator


class AIClassifierService:
    """
    AI 分类器服务。

    用法：
        registry = ProviderRegistry()
        registry.register(MockAIClassifierProvider())
        validator = AIResultValidator(taxonomy)
        service = AIClassifierService(registry, validator)

        result = service.classify(request)
    """

    def __init__(
        self,
        registry: ProviderRegistry,
        validator: AIResultValidator,
        default_provider: Optional[str] = None,
        timeout_seconds: float = 30,
    ):
        """
        Args:
            registry: Provider 注册表
            validator: AI 结果验证器
            default_provider: 默认 Provider 名称（可选）
            timeout_seconds: 超时秒数
        """
        self.registry = registry
        self.validator = validator
        self.default_provider = default_provider
        self.timeout_seconds = timeout_seconds

    def classify(
        self,
        request: AIClassificationRequest,
        provider_name: Optional[str] = None,
    ) -> ValidatedAIClassificationResult:
        """
        执行 AI 分类。

        Args:
            request: AI 分类请求
            provider_name: 指定 Provider 名称（可选，默认使用 default_provider）

        Returns:
            ValidatedAIClassificationResult

        Raises:
            ProviderNotFoundError: Provider 不存在
            ProviderConfigurationError: Provider 配置错误
            ProviderTimeoutError: Provider 执行超时
            ProviderExecutionError: Provider 执行错误
            AIResponseValidationError: 响应验证失败
        """
        # 确定 Provider
        name = provider_name or self.default_provider
        if name is None:
            providers = self.registry.list_providers()
            if not providers:
                raise ProviderNotFoundError(
                    "No providers registered and no default_provider specified"
                )
            name = providers[0]

        # 获取 Provider
        try:
            provider = self.registry.get(name)
        except AIClassifierError as e:
            raise ProviderNotFoundError(str(e)) from e

        # 检查 Provider 健康状态
        if not provider.health_check():
            raise ProviderConfigurationError(
                f"Provider '{name}' health check failed"
            )

        # 执行分类（带超时控制）
        response = self._call_provider_with_timeout(provider, request, name)

        # 验证响应
        deterministic_result = request.deterministic_result
        try:
            result = self.validator.validate(
                request=request,
                response=response,
                deterministic_result=deterministic_result,
            )
        except AIResponseValidationError:
            raise
        except Exception as e:
            raise AIResponseValidationError(
                f"Validation failed: {e}"
            ) from e

        return result

    def _call_provider_with_timeout(
        self,
        provider,
        request: AIClassificationRequest,
        provider_name: str,
    ) -> AIClassificationResponse:
        """
        调用 Provider.classify，支持超时控制。

        使用线程实现超时。注意：线程无法被强制终止，
        超时后线程仍可能在后台运行，但主线程会收到 ProviderTimeoutError。
        """
        result_holder = {}
        exception_holder = {}

        def _worker():
            try:
                result_holder["response"] = provider.classify(request)
            except Exception as e:
                exception_holder["error"] = e

        thread = threading.Thread(
            target=_worker,
            daemon=True,
            name=f"ai-classify-{provider_name}",
        )
        thread.start()
        thread.join(timeout=self.timeout_seconds)

        if thread.is_alive():
            # 线程仍在运行，说明超时
            raise ProviderTimeoutError(
                f"Provider '{provider_name}' timed out after "
                f"{self.timeout_seconds}s"
            )

        if "error" in exception_holder:
            error = exception_holder["error"]
            if isinstance(error, ProviderTimeoutError):
                raise error
            if isinstance(error, ProviderExecutionError):
                raise error
            if isinstance(error, ProviderConfigurationError):
                raise error
            # 其他异常包装为 ProviderExecutionError
            raise ProviderExecutionError(
                f"Provider '{provider_name}' execution failed: {error}"
            ) from error

        if "response" not in result_holder:
            raise ProviderExecutionError(
                f"Provider '{provider_name}' returned no result"
            )

        return result_holder["response"]
