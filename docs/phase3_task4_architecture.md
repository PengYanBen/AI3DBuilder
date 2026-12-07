# Phase 3 Task 4 — AI Classifier Interface Architecture

## 架构概览

```
Asset Manifest
      |
      v
AIClassificationRequestBuilder
      |
      v
AIClassificationRequest
      |
      v
AIClassifierService
      |
      v
ProviderRegistry → AIClassifierProvider (Mock / Future: OpenAI / NVIDIA / Gemini / Local)
      |
      v
AIClassificationResponse
      |
      v
AIResultValidator ← ClassificationTaxonomy
      |
      v
ValidatedAIClassificationResult
      |
      v
Caller / Future Result Resolver
```

## 模块职责

| 模块 | 职责 |
|------|------|
| `models.py` | 定义 AIClassificationRequest, AIClassificationResponse, ClassificationEvidence, ImageInput, ValidatedAIClassificationResult |
| `exceptions.py` | 定义所有 AI 分类器异常层级 |
| `base.py` | AIClassifierProvider 抽象基类 |
| `provider_registry.py` | Provider 注册、获取、注销管理 |
| `mock_provider.py` | 测试用 Mock Provider，支持模拟各种场景 |
| `result_validator.py` | 验证 AI 响应的合法性（身份、Taxonomy、数值、完整性、冲突） |
| `request_builder.py` | 从 Manifest 构建 AIClassificationRequest |
| `classifier_service.py` | 统一调度入口，协调 Registry + Provider + Validator |

## 调用关系

1. `AIClassificationRequestBuilder.build(manifest)` → `AIClassificationRequest`
2. `AIClassifierService.classify(request)` → `ValidatedAIClassificationResult`
   - 内部调用 `ProviderRegistry.get(name)` → `AIClassifierProvider`
   - 内部调用 `Provider.classify(request)` → `AIClassificationResponse`
   - 内部调用 `AIResultValidator.validate(request, response)` → `ValidatedAIClassificationResult`
3. `ValidatedAIClassificationResult.to_classification_result_dict()` → ClassificationResult 兼容字典

## 安全边界

- Provider 不允许直接操作数据库
- Provider 不允许修改 Manifest
- Provider 不允许自行绕过 Taxonomy
- AI 返回的文本全部视为不可信数据
- Validator 是核心安全模块，所有 AI 响应必须经过验证
