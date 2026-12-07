# Phase 3 — Task 3 完成报告：混合资产分类系统

## 任务范围

Task 3 实现混合资产分类系统的核心组件：分类体系定义、旧数据迁移、确定性分类器。

## 完成内容

### Part A — Taxonomy Audit（分类体系审计）

**目标**：确保分类体系的一致性，特别是 `unknown` subcategory 的语义。

**修改**：
- `tools/python/classification_taxonomy.py:73` — `unknown` subcategory 仅添加到 `other` category
- `schemas/classification_taxonomy_v1.json` — 修改 subcategory 描述文本
- `tests/python/test_classification_taxonomy.py` — `test_unknown_subcategory_only_for_other` 替换 `test_unknown_subcategory_always_valid`

**结果**：31 个 taxonomy 测试全部通过。

### Part B — Legacy Migration Design（旧数据迁移设计）

**目标**：将 45 个现有 Manifest 的旧分类值迁移到新分类体系。

**新建文件**：
| 文件 | 说明 |
|------|------|
| `schemas/classification_migration_v1.json` | 迁移规则 JSON Schema |
| `schemas/classification_migration_v1_data.json` | 13 条 category + 2 条 subcategory + 5 条 provenance 映射 |
| `tools/python/classification_migrator.py` | ClassificationMigrator（dry-run + migrate + backup） |

**迁移规则**：
- `unknown` → `other.unknown`（证据不足时返回 other.unknown）
- 旧 category 枚举值（building_part, sidewalk, signage 等）映射到新体系
- Human override 保护：provenance=human 的 Manifest 不被覆盖
- 幂等性：已迁移的 Manifest 不会被重复处理

**Dry-run 验证**：45 个 Manifest 全部 `unknown → other`，状态 `migrated`。

### Part C — Deterministic Classifier（确定性分类器）

**目标**：实现基于规则的确定性分类器，支持从 Manifest 提取特征并分类。

**新建文件**：
| 文件 | 说明 |
|------|------|
| `tools/python/classifier/__init__.py` | 包入口 |
| `tools/python/classifier/classification_result.py` | ClassificationResult 数据结构 |
| `tools/python/classifier/classification_rules.py` | 5 种规则类型 + RuleEngine + ~40 条默认规则 |
| `tools/python/classifier/deterministic_classifier.py` | DeterministicClassifier 主入口 |

**规则类型**：
1. **FilenameRule** (score=0.3) — 文件名关键词匹配
2. **NodeNameRule** (score=0.2) — 节点名关键词匹配
3. **MeshNameRule** (score=0.2) — mesh 名关键词匹配
4. **MaterialTagRule** (score=0.1) — 材质名提取标签（不贡献分类分数）
5. **DimensionRule** (score=0.1) — 尺寸辅助判断

**默认规则覆盖**：
- Architecture: wall, door, window, floor, roof, stairs, building
- Structural: column, beam, foundation
- Nature: tree, rock, plant, terrain
- Vehicle: car, truck, aircraft
- Character: human, creature, robot
- Environment: road, water, bridge
- Prop: furniture, street_furniture, decoration
- Material tags: metal, wood, concrete, brick, glass, stone, fabric, asphalt

**置信度计算**：
- `confidence = min(sum(matched_rule_scores), 1.0)`
- 低于 `confidence_threshold`（默认 0.3）时 `needs_review = true`
- 冲突（多 category 或同 category 多 subcategory 有分数）时 `needs_review = true`
- 冲突会降低 confidence（乘以 0.8）

**确定性保证**：
- 规则按定义顺序执行
- 不依赖随机数、文件扫描顺序或不稳定遍历
- 相同输入 + 相同规则版本 = 相同输出

**分类器元数据**：
- `classifier_name = "deterministic_rules_v1"`
- `classifier_version = "1.0"`
- `provenance = "rules"`

### Part D — 测试

**新建文件**：`tests/python/test_deterministic_classifier.py`

**15 个测试场景 + 元数据测试**：
| 测试组 | 场景 | 测试数 |
|--------|------|--------|
| Test1 | Filename 分类 | 4 |
| Test2 | NodeName 分类 | 2 |
| Test3 | MeshName 分类 | 2 |
| Test4 | MaterialTag 提取 | 4 |
| Test5 | Dimension 辅助 | 2 |
| Test6 | 多规则冲突 | 2 |
| Test7 | 低置信度 | 1 |
| Test8 | Unknown 结果 | 1 |
| Test9 | 不合法分类拒绝 | 1 |
| Test10 | 确定性相同结果 | 2 |
| Test11 | Role-Category 兼容 | 2 |
| Test12 | Manifest 不被修改 | 1 |
| Test13 | MatchedRules 可追溯 | 2 |
| Test14 | 迁移 Dry-Run | 2 |
| Test15 | HumanOverride 保护 | 2 |
| Metadata | 分类器元数据 | 2 |
| **合计** | | **32** |

**测试结果**：
```
Ran 32 tests in 0.153s — OK
```

**回归测试**：
```
Ran 88 tests in 7.636s — OK
```
（31 taxonomy + 57 manifest_repository）

### Part E — 交付文档

| 文件 | 说明 |
|------|------|
| `docs/phase3_legacy_migration_plan.md` | 迁移计划文档 |
| `docs/phase3_task3_report.md` | 本报告 |

## 修复的问题

| 问题 | 修复方式 |
|------|----------|
| `unknown` subcategory 被添加到所有 category | 修改为仅 `other` category 添加 `unknown` |
| MaterialTagRule-only 场景的 IndexError | 添加空 `category_scores` 检查 |
| `validate_role_for_category` 返回 bool 但测试用 tuple 解包 | 修改测试代码 |
| 同 category 多 subcategory 冲突未检测 | 增加 subcategory 冲突检测逻辑 |

## 实际命令及退出码

| 命令 | 退出码 | 说明 |
|------|--------|------|
| `"C:/Users/11581/.local/bin/python3.14.exe" -m unittest tests.python.test_deterministic_classifier -v` | 0 | 32 tests OK |
| `"C:/Users/11581/.local/bin/python3.14.exe" -m unittest tests.python.test_classification_taxonomy tests.python.test_manifest_repository -v` | 0 | 88 tests OK |

## 尚未解决的问题

1. **旧 Schema category 枚举值未实际出现在数据中**：所有 45 个 Manifest 都使用 `unknown`，迁移规则中的 building_part/sidewalk/signage 等映射尚未在真实数据上验证
2. **DimensionRule 的坐标系假设**：当前使用通用逻辑（sorted dimensions），未区分 Y-up vs Z-up 坐标系
3. **冲突检测的粒度**：当前检测 category 级和 subcategory 级冲突，但不检测 role 级冲突

## 下一阶段任务

| Task | 说明 |
|------|------|
| Task 4 | 定义 AI 分类器接口（provider-neutral） |
| Task 5 | 实现多来源分类保存（classification_history） |
| Task 6 | 更新 Manifest Schema 和 SQLite schema |
| Task 7 | 重写 AnnotationEditor UI（枚举下拉框） |
| Task 8 | 编写测试验证完整分类流程 |
