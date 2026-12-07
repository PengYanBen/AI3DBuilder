# Phase 3 Task 4 — AI Classifier Interface API

## Provider 注册示例

```python
from ai.provider_registry import ProviderRegistry
from ai.mock_provider import MockAIClassifierProvider

registry = ProviderRegistry()
registry.register(MockAIClassifierProvider())

# 查询
print(registry.list_providers())  # ["mock"]
print(registry.has_provider("mock"))  # True

# 获取
provider = registry.get("mock")

# 注销
registry.unregister("mock")
```

## Mock Provider 使用示例

```python
from ai.mock_provider import MockAIClassifierProvider
from ai.models import AIClassificationRequest
from ai.exceptions import ProviderExecutionError, ProviderTimeoutError

# 默认返回合法分类
provider = MockAIClassifierProvider()

# 自定义返回结果
custom_response = MockAIClassifierProvider.create_response(
    request, category="nature", subcategory="tree", confidence=0.7
)
provider = MockAIClassifierProvider(response=custom_response)

# 模拟异常
provider = MockAIClassifierProvider(error=ProviderExecutionError("test"))

# 模拟超时
provider = MockAIClassifierProvider(delay_seconds=5)
```

## Service 调用示例

```python
from ai.classifier_service import AIClassifierService
from ai.provider_registry import ProviderRegistry
from ai.result_validator import AIResultValidator
from ai.mock_provider import MockAIClassifierProvider
from ai.request_builder import AIClassificationRequestBuilder
from classification_taxonomy import ClassificationTaxonomy

# 初始化
taxonomy = ClassificationTaxonomy("schemas/classification_taxonomy_v1_data.json")
taxonomy.load()
validator = AIResultValidator(taxonomy)
registry = ProviderRegistry()
registry.register(MockAIClassifierProvider())
service = AIClassifierService(registry, validator, default_provider="mock")

# 从 Manifest 构建请求
builder = AIClassificationRequestBuilder()
manifest = load_manifest("data/manifests/asset_xxx.json")
request = builder.build(manifest, deterministic_result=det_result.to_dict())

# 执行 AI 分类
result = service.classify(request)
print(result.category, result.subcategory, result.confidence)
print(result.needs_review)
print(result.conflicts_with_deterministic)

# 转换为 ClassificationResult 兼容格式
cr_dict = result.to_classification_result_dict()
```

## 异常类型

| 异常 | 说明 |
|------|------|
| `AIClassifierError` | 基类 |
| `ProviderNotFoundError` | Provider 不存在 |
| `ProviderConfigurationError` | Provider 配置错误 |
| `ProviderTimeoutError` | Provider 执行超时 |
| `ProviderExecutionError` | Provider 执行错误 |
| `AIResponseValidationError` | AI 响应验证失败 |

## 数据模型

### AIClassificationRequest

| 字段 | 类型 |! | 说明 |
|------|------|------|
| request_id | str | UUID 自动生成 |
| asset_id | str | Manifest asset_id |
| asset_key | str | 稳定逻辑标识 |
| taxonomy_version | str | 分类体系版本 |
| asset_name | str | 资产文件名 |
| source_format | str | 文件扩展名 |
| node_names | Tuple[str, ...] | 节点名列表 |
| mesh_names | Tuple[str, ...] | mesh 名列表 |
| material_names | Tuple[str, ...] | 材质名列表 |
| dimensions | Dict | {x, y, z} |
| bounds | Dict | {min, max, dimensions} |
| mesh_count | int | mesh 数量 |
| node_count | int | 节点数量 |
| existing_classification | Optional[Dict] | 当前分类 |
| deterministic_result | Optional[Dict] | 确定性分类器结果 |
| image_inputs | Tuple[ImageInput, ...] | 图片引用 |
| metadata | Dict | 附加元数据 |

### AIClassificationResponse

| 字段 | 类型 | 说明 |
|------|------|------|
| request_id | str | 必须与 Request 一致 |
| asset_id | str | 必须与 Request 一致 |
| provider_name | str | Provider 名称 |
| model_name | str | 模型名称 |
| model_version | Optional[str] | 模型版本 |
| taxonomy_version | str | 分类体系版本 |
| category | str | 主分类 |
| subcategory | str | 子分类 |
| role | str | 组装角色 |
| facade_orientation | str | 立面朝向 |
| confidence | float | 0.09-1.0 |
| tags | Tuple[str, ...] | 标签 |
| description | Optional[str] | 描述 |
| reasoning_summary | Optional[str] | 推理摘要 |
| evidence | Tuple[ClassificationEvidence, ...] | 结构化证据 |
| needs_review | bool | 是否需要审核 |
| warnings | Tuple[str, ...] | 警告 |
| response_metadata | Dict | Provider 元数据 |

### ValidatedAIClassificationResult

| 字段 | 类型 | 说明 |
|------|------|------|
| response | AIClassificationResponse | 原始响应 |
| validation_warnings | Tuple[str, ...] | 验证警告 |
| needs_review | bool | 最终审核决定 |
| conflicts_with_deterministic | bool | 与确定性分类器冲突 |
| conflict_description | Optional[str] | 冲突描述 |
