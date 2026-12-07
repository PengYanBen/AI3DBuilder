# Phase 3 Task 5 — 最终报告

**日期**: 2026-12-06  
**任务**: 多来源分类与分类历史系统  
**状态**: ✅ 完成

---

## 1. 交付物清单

### 1.1 新增文件

| 文件 | 说明 |
|------|------|
| `tools/python/classifier/history/__init__.py` | 包入口，导出所有公共类 |
| `tools/python/classifier/history/classification_source.py` | ClassificationSource 枚举（rules/ai/human） |
| `tools/python/classifier/history/classification_candidate.py` | ClassificationCandidate 数据模型 |
| `tools/python/classifier/history/classification_decision.py` | ClassificationDecision + DecisionType |
| `tools/python/classifier/history/classification_event.py` | ClassificationEvent + EventType |
| `tools/python/classifier/history/classification_resolver.py` | ClassificationResolver 解析器 |
| `tools/python/classifier/history/classification_history_repository.py` | ClassificationHistoryRepository 存储库 |
| `tests/python/test_classification_source.py` | ClassificationSource 测试（9 项） |
| `tests/python/test_classification_candidate.py` | ClassificationCandidate 测试（12 项） |
| `tests/python/test_classification_decision.py` | ClassificationDecision 测试（7 项） |
| `tests/python/test_classification_event.py` | ClassificationEvent 测试（9 项） |
| `tests/python/test_classification_resolver.py` | ClassificationResolver 测试（14 项） |
| `tests/python/test_classification_history_repository.py` | ClassificationHistoryRepository 测试（13 项） |
| `docs/phase3_task5_pre_implementation_audit.md` | 实现前审计文档 |
| `docs/phase3_task5_report.md` | 本报告 |

### 1.2 修改文件

| 文件 | 修改内容 |
|------|----------|
| `tools/python/database.py` | DB_SCHEMA_VERSION 2→3，添加 3 张分类历史表 |

### 1.3 未修改文件（遵守约束）

- `schemas/asset_manifest_v1.json` — Manifest Schema（Task 6 负责）
- `tools/python/classifier/classification_result.py` — Task 1-4 成果
- `tools/python/classifier/ai/` — 整个目录（Task 4 成果）
- `tools/python/asset_scanner.py` — 扫描流程不变
- `tools/python/manifest_repository.py` — Phase 2 成果

---

## 2. 数据模型

### 2.1 ClassificationSource

```
ClassificationSource(str, Enum):
    RULES = "rules"    # 优先级 1
    AI = "ai"          # 优先级 2
    HUMAN = "human"    # 优先级 3（最高）
```

- `from_provenance(provenance)` — 从 ClassificationResult.provenance 值转换
- `priority` 属性 — 数值越大优先级越高

### 2.2 ClassificationCandidate

分类候选：来自 Rule/AI/Human 的分类提议。

关键字段：
- `candidate_id` — 确定性哈希（相同输入 = 相同 ID）
- `source` — ClassificationSource
- `category/subcategory/role` — 分类字段
- `confidence` — 规则置信评分（0.0-1.0，clamp）
- `provider_name/model_name/model_version` — AI 来源元数据
- `input_fingerprint` — 输入指纹（确定性验证）
- `to_classification_result_dict()` — 转换为 ClassificationResult 兼容格式

关键方法：
- `from_classification_result(result_dict, ...)` — 从 ClassificationResult 创建 Candidate
- `to_dict()` / `from_dict()` — 序列化/反序列化

### 2.3 ClassificationDecision

分类决策：对候选的 accept/reject/override/restore 操作。

```python
DecisionType:
    ACCEPT = "accept"    # 将候选提升为正式分类
    REJECT = "reject"    # 拒绝候选
    OVERRIDE = "override"  # 替换当前正式分类
    RESTORE = "restore"  # 恢复到之前的分类
```

关键字段：
- `previous_classification` — 决策前的分类
- `resulting_classification` — 决策后的分类
- `actor_type` — system/human

### 2.4 ClassificationEvent

分类事件：不可变的历史记录。

```python
EventType:
    CANDIDATE_CREATED   # 候选创建
    CANDIDATE_ACCEPTED  # 候选被接受
    CANDIDATE_REJECTED  # 候选被拒绝
    DECISION_OVERRIDDEN # 分类被覆盖
    DECISION_RESTORED   # 分类被恢复
```

工厂方法：
- `from_candidate(candidate)` — 创建 CANDIDATE_CREATED 事件
- `from_decision(decision, source, asset_id)` — 创建对应决策类型的事件

---

## 3. 核心架构

### 3.1 数据流

```
Rule/AI/Human → ClassificationResult → Candidate → Decision → Event → Current Classification
```

### 3.2 存储模型

| 层 | 存储位置 | 角色 |
|----|----------|------|
| 权威源 | `data/classification_history/{asset_key}.json` | JSON 文件，包含 candidates/decisions/events |
| 搜索索引 | SQLite 3 张新表 | 可重建的查询索引 |

双写原则：先写 JSON（权威源），再写 SQLite（搜索索引）。

### 3.3 Resolver 优先级规则

1. 已确认的人工分类不能被 AI/Rule 自动覆盖
2. 新的人工 override 可以替换旧人工分类
3. AI 和 Rule 结果仅作为 Candidate
4. 没有人工确认时，只有明确 accept 的结果才成为正式分类
5. 被 reject 的候选不能成为当前分类
6. restore 必须创建新事件
7. 分类结果冲突时不能自动猜测

### 3.4 SQLite Schema v3 新增表

```sql
classification_candidates (candidate_id, asset_key, asset_id, source, category, ...)
classification_decisions (decision_id, asset_key, candidate_id, decision_type, ...)
classification_events (event_id, asset_key, asset_id, event_type, source, ...)
```

---

## 4. 集成验证

### 4.1 Task 3 (DeterministicClassifier) → Candidate

```python
result = DeterministicClassifier().classify(manifest_record)
candidate = ClassificationCandidate.from_classification_result(
    result.to_dict(), asset_key=..., asset_id=...
)
# source = ClassificationSource.RULES
```

### 4.2 Task 4 (AIClassifierService) → Candidate

```python
validated = AIClassifierService().classify(request)
result_dict = validated.to_classification_result_dict()
candidate = ClassificationCandidate.from_classification_result(
    result_dict, asset_key=..., asset_id=...,
    provider_name=..., model_name=..., model_version=...,
)
# source = ClassificationSource.AI
```

### 4.3 Human → Candidate

```python
result = ClassificationResult(provenance="human", category="building", ...)
candidate = ClassificationCandidate.from_classification_result(
    result.to_dict(), asset_key=..., asset_id=...
)
# source = ClassificationSource.HUMAN
```

---

## 5. 故障恢复和幂等机制

### 5.1 幂等性

- `add_candidate()` — 检查 candidate_id 是否已存在，存在则返回已有事件
- `add_decision()` — 检查 decision_id 是否已存在，存在则返回已有事件

### 5.2 故障恢复

- `reconcile()` — 从分类历史 JSON 文件重建 SQLite 索引
- 原子写入 — `_save_history()` 使用 write-then-rename 模式

### 5.3 确定性

- `candidate_id` — 基于内容的确定性哈希（相同输入 = 相同 ID）
- `decision_id` — 基于内容的确定性哈希
- `event_id` — 基于内容的确定性哈希

---

## 6. 测试结果

### 6.1 Task 5 新增测试

| 测试文件 | 测试数 | 状态 |
|----------|--------|------|
| test_classification_source.py | 9 | ✅ 全通过 |
| test_classification_candidate.py | 12 | ✅ 全通过 |
| test_classification_decision.py | 7 | ✅ 全通过 |
| test_classification_event.py | 9 | ✅ 全通过 |
| test_classification_resolver.py | 14 | ✅ 全通过 |
| test_classification_history_repository.py | 13 | ✅ 全通过 |
| **合计** | **64** | **✅ 全通过** |

### 6.2 回归测试

| 测试范围 | 测试数 | 状态 |
|----------|--------|------|
| test_classification_taxonomy (Task 2) | — | ✅ 全通过 |
| test_deterministic_classifier (Task 3) | — | ✅ 全通过 |
| test_ai_classifier_* (Task 4, 7 文件) | — | ✅ 全通过 |
| test_manifest_repository (Phase 2) | — | ✅ 全通过 |
| **合计** | **197** | **✅ 全通过** |

### 6.3 总计

**64 (Task 5) + 197 (回归) = 261 个测试全部通过**

---

## 7. 约束遵守确认

| 约束 | 状态 |
|------|------|
| 不修改 Manifest Schema | ✅ 未修改 |
| 不修改 AnnotationEditor UI | ✅ 未修改 |
| 不修改 Task 4 接口 | ✅ 未修改 |
| Manifest 是权威源 | ✅ JSON 文件为权威源 |
| SQLite 是可重建索引 | ✅ reconcile() 可重建 |
| Candidate/Decision/Event/Current 分离 | ✅ 四层分离 |
| AI 输出不等于正式分类 | ✅ 仅作为 Candidate |
| Human 确认最高优先级 | ✅ Resolver 保护规则 |
| 不能仅通过 confidence 决定 | ✅ 需要 explicit accept |
| 确定性要求 | ✅ 确定性哈希 ID |

---

## 8. 后续依赖

Task 5 的成果为以下后续任务提供基础：

- **Task 6 (Manifest Schema 更新)** — 可在 Manifest 中添加 `classification_history_ref` 字段指向分类历史 JSON
- **Task 7 (AnnotationEditor UI)** — 可通过 ClassificationHistoryRepository 查询和展示分类历史
- **Task 8+ (分类流程集成)** — 可将 DeterministicClassifier 和 AIClassifierService 的输出通过 Candidate → Decision 流程管理
