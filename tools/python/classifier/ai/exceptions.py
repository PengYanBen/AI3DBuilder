"""
Phase 3 Task 4 — AI Classifier Exceptions

所有 AI 分类器相关异常的统一定义。

异常层级：
    AIClassifierError (基类)
        ├── ProviderNotFoundError
        ├── ProviderConfigurationError
        ├── ProviderTimeoutError
        ├── ProviderExecutionError
        └── AIResponseValidationError
"""


class AIClassifierError(Exception):
    """AI 分类器基础异常"""
    pass


class ProviderNotFoundError(AIClassifierError):
    """请求的 Provider 不存在于 Registry 中"""
    pass


class ProviderConfigurationError(AIClassifierError):
    """Provider 配置错误（缺少 API Key、模型路径等）"""
    pass


class ProviderTimeoutError(AIClassifierError):
    """Provider 执行超时"""
    pass


class ProviderExecutionError(AIClassifierError):
    """Provider 执行过程中发生错误"""
    pass


class AIResponseValidationError(AIClassifierError):
    """AI 响应未通过验证"""
    pass
