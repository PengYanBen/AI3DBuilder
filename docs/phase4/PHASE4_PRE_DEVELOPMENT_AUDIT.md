# Phase 4 开发前审查报告

> ⚠️ **此报告已被取代**  
> 本报告将 Phase 4 定义为"系统级连接器框架"（Asset Source Connector、AI Service Connector、Processing Connector），与项目原始开发计划中的 Phase 4 定义存在方向偏差。  
> Phase 4 的正确定义是 **Modular Connectors（3D 模块连接系统）**，请参阅新报告：  
> → [PHASE4_MODULAR_CONNECTORS_PLAN.md](./PHASE4_MODULAR_CONNECTORS_PLAN.md)  
> 本报告保留作为历史参考，不应作为 Phase 4 开发依据。

---

> **审查日期**: 2026-12-08  
> **审查范围**: Phase 4 — Connectors（系统级连接器层）  
> **审查方法**: 以实际代码为准，记录文档与代码的差异，确认现有架构、依赖关系、实际缺失能力  
> **审查结论**: Phase 4 可基于现有 AI Classifier Provider Interface 扩展，无需从零构建连接器框架

---

## A. 当前项目实际状态

### A.1 已完成阶段

| 阶段 | 内容 | 状态 | Git Commit |
|------|------|------|------------|
| Phase 1 | 项目脚手架、基础架构定义 | ✅ 完成 | 已提交 |
| Phase 2 | Asset Scanner（资产扫描与 Manifest 生成） | ✅ 完成 | 已提交 |
| Phase 3 Task 1-6 | AI 分类系统（Provider Interface、Mock、分类服务、历史记录、UI 服务） | ✅ 完成 | 已提交 |
| Phase 3 Task 7 Step 1-4.2.2 | 可靠性增强（错误处理、恢复机制、增量扫描、UI 稳定性） | ✅ 完成 | commit b8c04fb |
| Phase 3 Final Follow-up | 4 项可靠性修复 + 9 项故障注入测试 | ✅ 完成 | **未提交** |
| 开发管理策略 | DEVELOPMENT_POLICY.md + DEFERRED_ISSUES.md | ✅ 完成 | **未提交** |

### A.2 未提交变更

以下文件已修改/新增但尚未提交 Git：

| 文件 | 改动类型 | 说明 |
|------|----------|------|
| `tools/python/classification_ui_service.py` | 修改 | 修复 `_get_classification_detail` 中 UnboundLocalError；新增 `_RecoveryMarkerCreationError` |
| `tools/python/recovery_pending.py` | 修改 | 新增 `_validate_recovery_pending_structure()` 结构验证 |
| `tools/python/classifier/history/classification_history_repository.py` | 修改 | reconcile() 使用 `validate_manifest_record()` + 完整分类字段验证 |
| `tests/phase3_task7_step3_4_2_2/test_final_followup.py` | 新增 | 9 项故障注入测试 T18-T26 |
| `docs/DEVELOPMENT_POLICY.md` | 新增 | 开发流程与质量管理策略 |
| `docs/DEFERRED_ISSUES.md` | 新增 | 延期问题登记 |
| `README.md` | 修改 | 更新 Current Phase 状态 |

**测试状态**: 68 项测试全部通过（59 项旧测试 + 9 项新测试）

### A.3 文档与代码的差异

| 差异项 | 文档描述 | 实际代码 | 影响 |
|--------|----------|----------|------|
| ARCHITECTURE.md 第 8 节 "Connector system" | 建筑模块连接器（wall_edge, door_opening 等模块组装框架） | 代码中无实现，`addons/ai3d_builder/connectors/` 为空目录 | Phase 4 的 "Connectors" 是新概念，与原文档定义不同 |
| DEVELOPMENT_PLAN.md Phase 4 定义 | "连接器系统：模块化构建连接器" | 无实现 | 用户要求的 Phase 4 是系统级连接层，需重新定义 |
| `addons/ai3d_builder/connectors/` | 预留目录 | 仅含 `.gdignore` | 空目录，可作为 Phase 4 GDScript 端落地位置 |
| `addons/ai3d_builder/scanner/` | 预留目录 | 仅含 `.gdignore` | 空目录 |
| `addons/ai3d_builder/tools/` | 预留目录 | 仅含 `.gdignore` | 空目录 |

### A.4 当前代码规模概览

| 模块 | 文件数 | 总行数 | 关键接口 |
|------|--------|--------|----------|
| `tools/python/classifier/ai/` | 8 | ~700 | AIClassifierProvider, ProviderRegistry, AIClassifierService |
| `tools/python/classifier/history/` | 4 | ~500 | ClassificationHistoryRepository |
| `tools/python/` (根级) | 12 | ~3000 | AssetScanner, ManifestRepository, PathPolicy, Database 等 |
| `addons/ai3d_builder/` | ~20 | ~2000 | AssetRepositoryBridge, ConfigManager 等 |
| `tests/` | ~15 | ~1500 | 68 项测试 |
| `schemas/` | 7 | ~400 | JSON Schema 定义 |

---

## B. 现有架构复用分析

### B.1 AI Classifier Provider Interface — **高度可复用**

这是 Phase 4 最核心的复用资产。现有接口已具备连接器框架所需的全部基础能力：

```
tools/python/classifier/ai/
├── base.py                    # AIClassifierProvider 抽象基类
├── provider_registry.py       # ProviderRegistry 注册/查询/获取
├── classifier_service.py      # AIClassifierService 统一调度入口
├── exceptions.py              # 完整异常体系
├── mock_provider.py           # MockAIClassifierProvider 测试实现
├── models.py                  # 数据模型
├── request_builder.py         # AIClassificationRequestBuilder
└── result_validator.py        # AIResultValidator 验证器
```

**复用映射**:

| 现有组件 | Phase 4 角色 | 复用方式 |
|----------|-------------|----------|
| `AIClassifierProvider` | AI Service Connector 基类 | 直接继承或提取为更通用的 `ConnectorBase` |
| `ProviderRegistry` | Connector Registry | 扩展为支持多类型 Connector 的注册中心 |
| `AIClassifierService` | Connector 调度服务 | 泛化为统一 Connector 调度入口 |
| `exceptions.py` | Connector 异常体系 | 扩展新增 Asset Source 相关异常 |
| `MockAIClassifierProvider` | Mock Connector 模式参考 | 按相同模式创建 MockAssetSourceConnector |

**关键接口签名**:

```python
# base.py — AIClassifierProvider
class AIClassifierProvider(ABC):
    @property
    @abstractmethod
    def provider_name(self) -> str: ...
    
    @abstractmethod
    def classify(self, request: AIClassificationRequest) -> AIClassificationResponse: ...
    
    @abstractmethod
    def health_check(self) -> bool: ...
    
    @abstractmethod
    def get_capabilities(self) -> dict: ...

# provider_registry.py — ProviderRegistry
class ProviderRegistry:
    def register(self, provider: AIClassifierProvider) -> None: ...
    def get(self, provider_name: str) -> AIClassifierProvider: ...
    def list_providers(self) -> list[str]: ...
    def is_registered(self, provider_name: str) -> bool: ...

# classifier_service.py — AIClassifierService
class AIClassifierService:
    def __init__(self, registry: ProviderRegistry, timeout: float = 30.0): ...
    def classify(self, request: AIClassificationRequest) -> AIClassificationResponse: ...
    def health_check(self, provider_name: str = None) -> dict: ...
```

### B.2 Asset Scanner 模块 — **部分可复用**

现有资产扫描能力分散在多个模块中，没有统一接口。Phase 4 需要将这些能力封装为 Asset Source Connector。

| 现有组件 | 能力 | Phase 4 复用方式 |
|----------|------|------------------|
| `PathPolicy` | 安全路径检查、允许根目录管理 | 作为 LocalFilesystemConnector 的安全层 |
| `AssetScanner` | 主扫描调度器 | 作为 LocalFilesystemConnector 的扫描引擎 |
| `IncrementalScanner` | 增量扫描（SHA-256 + 版本号） | 作为 LocalFilesystemConnector 的增量能力 |
| `BlenderImporter` | Blender 文件导入 | 作为 LocalFilesystemConnector 的导入能力 |
| `ManifestRepository` | Manifest CRUD + SQLite 索引 | 作为 Connector 输出的存储层 |

### B.3 GDScript-Python 通信 — **可直接复用**

`AssetRepositoryBridge` 的通信模式已验证可靠，Phase 4 可直接复用：

- 通信方式：临时 JSON 文件 + Python 子进程 (`OS.execute`)
- 异步模式：WorkerThreadPool 避免阻塞主线程
- 错误处理：HTTP-style 状态码 + 错误消息

### B.4 配置系统 — **需扩展**

| 现有组件 | 能力 | Phase 4 需求 |
|----------|------|--------------|
| `ConfigManager` (GDScript) | 从 `data/config.json` 加载，已有 `ai_provider` 字段 | 需新增 `connectors` 配置段 |
| `AssetScanner.__init__` 参数 | Python 端配置通过参数传入 | 需新增 Connector 配置参数 |

### B.5 Schema 定义 — **可参考**

现有 Schema 定义模式可直接参考用于 Connector 配置 Schema：

- `schemas/asset_manifest_v1.json` / `v2.json` — 资产 Manifest 格式
- `schemas/classification_taxonomy_v1.json` — 分类体系
- `schemas/ai_classification_request_v1.json` / `response_v1.json` — AI 请求/响应格式
- `schemas/building_recipe_v1.json` — 建筑配方

---

## C. Phase 4 总体架构

### C.1 架构定位

Phase 4 Connectors 是**系统级连接层**，位于现有模块之上，提供统一的：

1. **Asset Source Connector** — 统一资产来源接口（本地文件系统、未来可扩展到云端资产库等）
2. **AI Service Connector** — 统一 AI 服务接口（复用现有 AIClassifierProvider，未来可扩展到其他 AI 能力）
3. **Processing Connector** — 统一处理组件接口（未来扩展，如格式转换、优化等）

### C.2 架构图

```mermaid
graph TB
    subgraph "Phase 4 — Connector Layer"
        CR[Connector Registry]
        
        subgraph "Asset Source Connectors"
            LFS[LocalFilesystemConnector]
            MOCK_AS[MockAssetSourceConnector]
        end
        
        subgraph "AI Service Connectors"
            AICL[AIClassifierConnector]
            MOCK_AI[MockAIConnector]
        end
        
        subgraph "Processing Connectors"
            PC[ProcessingConnector<br/>未来扩展]
        end
    end
    
    subgraph "Phase 3 — Existing Modules"
        AS[AssetScanner]
        MR[ManifestRepository]
        PP[PathPolicy]
        IS[IncrementalScanner]
        BI[BlenderImporter]
        AICS[AIClassifierService]
        PR[ProviderRegistry]
        AICP[AIClassifierProvider]
        CHR[ClassificationHistoryRepository]
    end
    
    subgraph "Godot UI Layer"
        ARB[AssetRepositoryBridge]
        CM[ConfigManager]
    end
    
    %% Connector Registry 管理
    CR --> LFS
    CR --> MOCK_AS
    CR --> AICL
    CR --> MOCK_AI
    CR --> PC
    
    %% Asset Source Connector 复用
    LFS --> PP
    LFS --> AS
    LFS --> IS
    LFS --> BI
    LFS --> MR
    
    %% AI Service Connector 复用
    AICL --> AICS
    AICL --> PR
    AICL --> AICP
    AICL --> CHR
    
    %% Godot 调用
    ARB --> CR
    CM --> CR
```

### C.3 Connector Base Interface 设计

```python
# tools/python/connector/base.py

class ConnectorBase(ABC):
    """所有 Connector 的抽象基类"""
    
    @property
    @abstractmethod
    def connector_name(self) -> str:
        """Connector 唯一标识"""
        ...
    
    @property
    @abstractmethod
    def connector_type(self) -> ConnectorType:
        """Connector 类型：ASSET_SOURCE / AI_SERVICE / PROCESSING"""
        ...
    
    @abstractmethod
    def connect(self) -> None:
        """建立连接，验证配置"""
        ...
    
    @abstractmethod
    def disconnect(self) -> None:
        """断开连接，释放资源"""
        ...
    
    @abstractmethod
    def health_check(self) -> ConnectorHealthStatus:
        """健康检查"""
        ...
    
    @abstractmethod
    def get_capabilities(self) -> dict:
        """返回 Connector 能力描述"""
        ...
```

### C.4 Connector Registry 设计

```python
# tools/python/connector/registry.py

class ConnectorRegistry:
    """统一 Connector 注册中心"""
    
    def register(self, connector: ConnectorBase) -> None: ...
    def unregister(self, connector_name: str) -> None: ...
    def get(self, connector_name: str) -> ConnectorBase: ...
    def list_by_type(self, connector_type: ConnectorType) -> list[str]: ...
    def list_all(self) -> list[str]: ...
    def is_registered(self, connector_name: str) -> bool: ...
```

### C.5 目录结构规划

```
tools/python/connector/
├── __init__.py
├── base.py                    # ConnectorBase, ConnectorType, ConnectorHealthStatus
├── registry.py                # ConnectorRegistry
├── exceptions.py              # ConnectorNotFoundError, ConnectorConfigurationError 等
├── config.py                  # ConnectorConfig 配置管理
├── asset_source/
│   ├── __init__.py
│   ├── base.py                # AssetSourceConnectorBase
│   ├── local_filesystem.py    # LocalFilesystemConnector
│   └── mock.py                # MockAssetSourceConnector
├── ai_service/
│   ├── __init__.py
│   ├── base.py                # AIServiceConnectorBase
│   ├── classifier.py          # AIClassifierConnector（复用现有 Provider）
│   └── mock.py                # MockAIServiceConnector
└── processing/
    ├── __init__.py
    └── base.py                # ProcessingConnectorBase（未来扩展）
```

---

## D. MVP 定义

### D.1 MVP 目标

建立最小可运行闭环：用户通过 Godot UI 选择资产来源 → Connector Registry 查找对应 Connector → Connector 执行扫描 → 返回资产列表 → 用户选择 AI 分类 → AI Service Connector 执行分类 → 结果写入 Manifest。

### D.2 MVP 必须包含

| 编号 | 能力 | 说明 |
|------|------|------|
| M1 | Connector Base Interface | `ConnectorBase` 抽象基类 + `ConnectorType` 枚举 + `ConnectorHealthStatus` |
| M2 | Connector Registry | 注册/查询/获取 Connector，按类型筛选 |
| M3 | LocalFilesystemConnector | 封装 PathPolicy + AssetScanner + IncrementalScanner + ManifestRepository |
| M4 | AIClassifierConnector | 封装现有 AIClassifierProvider + AIClassifierService |
| M5 | Mock Connectors | MockAssetSourceConnector + MockAIServiceConnector |
| M6 | Connector 配置 | `data/config.json` 新增 `connectors` 配置段 |
| M7 | 异常体系 | ConnectorNotFoundError, ConnectorConfigurationError, ConnectorConnectionError 等 |
| M8 | 集成测试 | 至少 10 项测试覆盖注册、查询、调用、错误路径 |

### D.3 MVP 不包含

- 云端资产来源 Connector（如 S3、Google Drive）
- 非 AI Classifier 的 AI 服务 Connector（如 AI 生成、AI 优化）
- Processing Connector（格式转换、LOD 生成等）
- Connector 动态加载/卸载
- Connector 权限隔离

---

## E. Task 开发计划

### E.1 Task 概览

| Task | 标题 | 依赖 | 预估测试数 | 优先级 |
|------|------|------|-----------|--------|
| Task 1 | Connector 架构和基础接口 | 无 | 4-6 | P0 |
| Task 2 | Connector Registry 和配置管理 | Task 1 | 5-7 | P0 |
| Task 3 | Asset Source Connector（LocalFilesystemConnector） | Task 1, 2 | 6-8 | P0 |
| Task 4 | AI Service Connector 集成 | Task 1, 2 | 4-6 | P0 |
| Task 5 | 集成测试与 Godot 调用入口 | Task 1-4 | 5-8 | P1 |

### E.2 Task 详细规划

#### Task 1: Connector 架构和基础接口

**目标**: 建立 Connector 层的基础抽象和类型系统

**交付物**:
- `tools/python/connector/__init__.py`
- `tools/python/connector/base.py` — ConnectorBase, ConnectorType, ConnectorHealthStatus
- `tools/python/connector/exceptions.py` — Connector 异常体系

**关键设计**:
- `ConnectorType` 枚举：ASSET_SOURCE, AI_SERVICE, PROCESSING
- `ConnectorHealthStatus` 数据类：is_healthy, message, last_check_time
- `ConnectorBase` 抽象方法：connector_name, connector_type, connect(), disconnect(), health_check(), get_capabilities()
- 异常：ConnectorNotFoundError, ConnectorConfigurationError, ConnectorConnectionError, ConnectorTimeoutError, ConnectorExecutionError

**验收标准**:
- 所有抽象类可被继承
- 异常类可被 raise 和 catch
- 4-6 项单元测试通过

#### Task 2: Connector Registry 和配置管理

**目标**: 建立统一注册中心和配置管理

**交付物**:
- `tools/python/connector/registry.py` — ConnectorRegistry
- `tools/python/connector/config.py` — ConnectorConfig

**关键设计**:
- `ConnectorRegistry`: register/unregister/get/list_by_type/list_all/is_registered
- 防止重复注册（与 ProviderRegistry 一致）
- `ConnectorConfig`: 从 dict 加载，验证必需字段，支持默认值
- 配置 Schema: connector_name, connector_type, enabled, config (dict)

**验收标准**:
- Registry 可注册/查询/获取 Connector
- 配置可从 dict 加载并验证
- 重复注册抛出异常
- 5-7 项单元测试通过

#### Task 3: Asset Source Connector

**目标**: 封装现有资产扫描能力为统一 Connector

**交付物**:
- `tools/python/connector/asset_source/__init__.py`
- `tools/python/connector/asset_source/base.py` — AssetSourceConnectorBase
- `tools/python/connector/asset_source/local_filesystem.py` — LocalFilesystemConnector
- `tools/python/connector/asset_source/mock.py` — MockAssetSourceConnector

**关键设计**:
- `AssetSourceConnectorBase` 继承 `ConnectorBase`，新增: scan(), get_asset_info(), supports_incremental()
- `LocalFilesystemConnector` 内部组合: PathPolicy + AssetScanner + IncrementalScanner + ManifestRepository
- `MockAssetSourceConnector` 返回预定义资产列表，用于测试

**验收标准**:
- LocalFilesystemConnector 可扫描本地目录并返回资产列表
- MockAssetSourceConnector 可返回预定义数据
- 健康检查可检测目录是否存在
- 6-8 项单元测试通过

#### Task 4: AI Service Connector 集成

**目标**: 将现有 AI Classifier Provider 封装为 Connector

**交付物**:
- `tools/python/connector/ai_service/__init__.py`
- `tools/python/connector/ai_service/base.py` — AIServiceConnectorBase
- `tools/python/connector/ai_service/classifier.py` — AIClassifierConnector
- `tools/python/connector/ai_service/mock.py` — MockAIServiceConnector

**关键设计**:
- `AIServiceConnectorBase` 继承 `ConnectorBase`，新增: classify(), get_supported_models()
- `AIClassifierConnector` 内部委托: AIClassifierProvider → AIClassifierService
- `MockAIServiceConnector` 复用 MockAIClassifierProvider 逻辑

**验收标准**:
- AIClassifierConnector 可通过 Registry 获取并调用 classify()
- MockAIServiceConnector 可返回预定义分类结果
- 健康检查可检测 Provider 是否可用
- 4-6 项单元测试通过

#### Task 5: 集成测试与 Godot 调用入口

**目标**: 端到端集成测试 + Godot UI 调用入口

**交付物**:
- `tests/phase4/` — 集成测试目录
- `addons/ai3d_builder/connectors/connector_bridge.gd` — GDScript Connector 调用桥（可选，视需求）

**关键设计**:
- 集成测试: 注册 Connector → 调用 scan → 调用 classify → 验证结果
- GDScript 调用桥复用 AssetRepositoryBridge 的临时文件 + 子进程模式
- 配置文件 `data/config.json` 新增 `connectors` 段

**验收标准**:
- 端到端测试: MockAssetSource → MockAIService → 验证结果
- 端到端测试: LocalFilesystem → MockAIService → 验证 Manifest
- 错误路径测试: 未注册 Connector、配置错误、连接失败
- 5-8 项集成测试通过

---

## F. 风险分析

| 风险 | 等级 | 影响 | 缓解措施 |
|------|------|------|----------|
| Connector 抽象过度，导致简单操作变复杂 | 中 | 开发效率下降 | MVP 只做 2 种 Connector，不过度抽象 |
| LocalFilesystemConnector 与现有 AssetScanner 职责重叠 | 中 | 代码重复 | Connector 作为门面（Facade），委托给现有模块，不重新实现 |
| AIClassifierConnector 与现有 AIClassifierService 双重调度 | 低 | 性能开销 | Connector 直接委托 Provider，跳过 Service 层 |
| 配置系统扩展可能破坏现有 config.json | 中 | 现有功能受影响 | 新增 `connectors` 段为可选字段，默认值保证向后兼容 |
| Godot 调用桥新增可能引入通信 bug | 低 | UI 功能异常 | 复用 AssetRepositoryBridge 已验证的通信模式 |
| Phase 3 Final Follow-up 未提交 Git | 低 | 代码丢失 | Task 1 开始前先提交 |

---

## G. 完成标准

### G.1 Phase 4 整体完成标准

- [ ] Connector Base Interface 定义完成，可被继承
- [ ] Connector Registry 可注册/查询/获取 Connector
- [ ] LocalFilesystemConnector 可扫描本地目录
- [ ] AIClassifierConnector 可调用 AI 分类
- [ ] Mock Connector 支持测试
- [ ] 配置系统支持 Connector 配置
- [ ] 异常体系完整
- [ ] 至少 25 项测试通过
- [ ] 端到端集成测试通过
- [ ] 文档更新（ARCHITECTURE.md 新增 Connector 章节）

### G.2 各 Task 完成标准

每个 Task 必须满足 `DEVELOPMENT_POLICY.md` 的 5 步验收流程：
1. 代码实现完成
2. 单元测试通过
3. P0 问题清零
4. 代码审查通过
5. 文档更新完成

---

## H. 下一步执行指令

### H.1 立即行动

1. **提交未提交的变更** — Final Follow-up 修改 + 开发管理策略文档应先提交 Git
2. **创建 Phase 4 开发分支** — `git checkout -b phase4-connectors`
3. **开始 Task 1** — Connector 架构和基础接口

### H.2 执行顺序

```
提交未提交变更 → 创建分支 → Task 1 → Task 2 → Task 3 → Task 4 → Task 5 → 合并分支
```

### H.3 注意事项

- Task 1-4 有依赖关系，必须顺序执行
- Task 3 和 Task 4 可并行开发（都依赖 Task 1+2，但彼此独立）
- 每个 Task 完成后需运行全部测试确保无回归
- 遵循 `DEVELOPMENT_POLICY.md` 的验收流程
- P0 问题必须当 Task 内修复，P1 可登记到 `DEFERRED_ISSUES.md`

---

*本报告基于 2026-12-08 的代码状态编写。后续开发中如发现与报告不符的情况，应以实际代码为准并更新本报告。*
