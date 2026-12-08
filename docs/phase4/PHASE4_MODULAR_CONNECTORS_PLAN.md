# Phase 4 — Modular Connectors 开发规划

> **规划日期**: 2026-12-08  
> **Phase 定义**: 3D 模块连接系统 — 让 AI3DBuilder 理解不同 3D 资产之间的连接关系，使 Agent 可以利用本地零散的模型组件，自动识别、匹配和组合出完整的建筑或环境结构  
> **规划依据**: `DEVELOPMENT_PLAN.md` Phase 4、`ARCHITECTURE.md` 第 8 节、`AGENT_TOOL_SPEC.md` 第 8-9 节、`asset_manifest_v2.json` connector 定义、实际代码审查  
> **取代文档**: `PHASE4_PRE_DEVELOPMENT_AUDIT.md`（该报告将 Phase 4 定义为系统级连接器框架，方向偏差，已被本报告取代）

---

## A. Phase 4 定位与目标

### A.1 核心定位

Phase 4 的目标是建立 **3D 模块连接系统（Modular Connectors）**，不是通用系统级连接器框架。

一个建筑资产包中包含墙体、墙角、门框、门、窗框、窗户、地板、屋顶、楼梯等模块。系统应当能够：

1. **识别**这些资产的连接位置、方向、尺寸和兼容关系
2. **匹配**两个资产的连接点是否兼容
3. **验证**连接结果是否正确
4. 为后续 Phase 5（Recipe/Composer）提供**稳定的数据接口**

### A.2 Phase 4 职责边界

| Phase | 职责 |
|-------|------|
| Phase 3 | 资产扫描、分类、Manifest 管理（已完成） |
| **Phase 4** | **Connector 数据模型、检测、兼容、匹配、验证** |
| Phase 5 | Recipe / Composer：根据连接规则组合多个资产 |
| Phase 6 | Prefab Generation：生成 Godot 场景和 Prefab |

Phase 4 **不负责**：
- 完整建筑自动规划（Phase 5）
- Godot 场景生成（Phase 6）
- 大规模资产下载
- 完整 Recipe 系统（Phase 5）
- 完整 Agent MCP 工具体系（Phase 8）

### A.3 Phase 4 必须解决的核心问题

1. **Connector Data Model** — 统一的 3D 连接点数据模型
2. **Connector Detection** — 连接点识别（显式标注 + 几何推断 + AI 辅助）
3. **Connector Compatibility** — 连接兼容性判断（类型、方向、尺寸、标签）
4. **Connector Matching** — 连接点匹配算法（候选组合 + 推荐 Transform + 评分）
5. **Connector Validation** — 连接结果验证（重合、方向、尺寸、占用、穿插）

---

## B. 当前项目代码审查结果

### B.1 已有 Connector 相关定义

| 来源 | 内容 | 状态 |
|------|------|------|
| `ARCHITECTURE.md` 第 8 节 | Connector system 完整定义：类型化附着框架、类型枚举、坐标系约定、容差默认值、匹配测试项 | ✅ 规范已定义 |
| `asset_manifest_v2.json` 第 573-647 行 | `connector` Schema：connector_id, type, local_position, local_rotation_deg, compatibility_tags, profile, provenance, confidence, review_status, notes | ✅ Schema 已定义 |
| `asset_manifest_v2.json` 第 372-377 行 | Manifest 顶层 `connectors` 数组字段 | ✅ Schema 已定义 |
| `building_recipe_v1.json` 第 137-143 行 | `connector_constraint`：source_connector_id, target_module_id, target_connector_id | ✅ Schema 已定义 |
| `building_recipe_v1.json` 第 152-173 行 | `placement.mode: "connector_attach"` + target_connector_id + source_connector_id | ✅ Schema 已定义 |
| `AGENT_TOOL_SPEC.md` 第 8 节 | `suggest_connectors` 工具定义 | ✅ 工具契约已定义 |
| `AGENT_TOOL_SPEC.md` 第 9 节 | `update_asset_connectors` 工具定义 | ✅ 工具契约已定义 |

### B.2 已有但无实现的预留位置

| 位置 | 内容 | 状态 |
|------|------|------|
| `addons/ai3d_builder/connectors/` | 空目录，仅有 `.gdignore` | 预留 |
| `ARCHITECTURE.md` 第 160-162 行 | `connector_generator.gd`, `connector_matcher.gd` | 预留，未实现 |

### B.3 现有代码中 Connector 实现

**结论：现有 Python 代码中没有任何 connector 相关实现。** grep 搜索 "connector" 在 `tools/python/` 中无匹配。Phase 4 需要从零实现 Connector 业务逻辑，但可以复用现有基础设施。

### B.4 现有模块复用分析

| 现有模块 | Phase 4 复用方式 | 复用程度 |
|----------|------------------|----------|
| `ManifestRepository` | Connector 数据存储在 Manifest 的 `connectors` 数组中，通过 ManifestRepository CRUD 操作管理 | **直接复用** |
| `asset_manifest_v2.json` | Connector Schema 已定义在 Manifest 中，无需新建独立 Schema | **直接复用** |
| `GeometryAnalyzer` | 几何推断需要调用 GeometryAnalyzer 提取的 bounds、nodes、dimensions 数据 | **数据复用** |
| `manifest_writer.py` | `create_manifest_record` 和 `validate_manifest_record` 已支持 connectors 字段 | **直接复用** |
| `AIClassifierProvider` | AI 辅助识别 Connector 位置时，可复用 Provider 接口模式（不是直接复用分类 Provider） | **模式参考** |
| `PathPolicy` | Connector 外部 JSON 文件读取时，路径安全检查 | **直接复用** |
| `AssetRepositoryBridge` | Godot UI 调用 Connector 功能时，复用临时文件 + Python 子进程通信模式 | **模式参考** |

### B.5 坐标系现状

| 坐标系 | 定义 | 来源 |
|--------|------|------|
| 源文件坐标系 | glTF/GLB: +Y up, -Z forward；FBX/OBJ: +Y up | `geometry_analyzer.py` 第 89-93 行 |
| 分析坐标系（Blender 内部） | +Z up, -Y forward | `geometry_analyzer.py` 第 151-152 行 |
| Godot 世界坐标系 | +Y up, X-Z ground plane, -Z forward | `ARCHITECTURE.md` 第 80-86 行 |
| Manifest 存储坐标系 | `coordinate_frame` 记录源文件坐标系；bounds 使用 `asset_local` 参考 | `asset_manifest_v2.json` 第 112-169 行 |
| Connector 坐标系约定 | 本地 +Y 为上，-Z 为向外/前方方向 | `ARCHITECTURE.md` 第 308-309 行 |

---

## C. Connector 数据模型

### C.1 数据模型定义

Connector 数据模型已在 `asset_manifest_v2.json` 中定义。Phase 4 直接使用该定义，不另建独立 Schema。

```json
{
  "connector_id": "left_edge",
  "type": "wall_edge",
  "local_position": [-2.0, 1.5, 0.0],
  "local_rotation_deg": [0.0, -90.0, 0.0],
  "compatibility_tags": ["wall"],
  "profile": {
    "width_m": 0.25,
    "height_m": 3.0,
    "depth_m": 0.0
  },
  "provenance": "rule_generated",
  "confidence": 0.7,
  "review_status": "needs_review",
  "notes": ""
}
```

### C.2 Connector 类型枚举

| 类型 | 含义 | 兼容目标 |
|------|------|----------|
| `wall_edge` | 墙体左右端面 | wall_edge, wall_corner |
| `wall_top` | 墙体顶部 | wall_bottom, floor_edge, roof_edge |
| `wall_bottom` | 墙体底部 | wall_top, floor_edge, foundation |
| `door_opening` | 门洞开口边界 | door_frame（门框） |
| `window_opening` | 窗洞开口边界 | window_frame（窗框） |
| `floor_edge` | 地板边缘 | floor_edge, wall_bottom |
| `roof_edge` | 屋顶边缘 | roof_edge, wall_top |
| `road_edge` | 道路边缘 | road_edge, sidewalk_edge |
| `generic_attach` | 通用附着点 | generic_attach |

### C.3 Provenance（来源）枚举

| 来源 | 含义 | 自动批准 |
|------|------|----------|
| `manual` | 人工标注 | ✅ 可自动批准 |
| `rule_generated` | 规则生成 | 需 pack-specific 规则允许才可自动批准 |
| `ai_suggested` | AI 建议 | ❌ 必须人工审核 |

### C.4 Review Status 枚举

| 状态 | 含义 |
|------|------|
| `unreviewed` | 未审核 |
| `needs_review` | 需审核 |
| `approved` | 已批准 |
| `rejected` | 已拒绝 |

### C.5 数据存储方案

**Connector 数据存储在 Manifest 的 `connectors` 数组中**，通过 ManifestRepository 进行 CRUD 操作。

理由：
1. Manifest V2 Schema 已定义 `connectors` 字段
2. Connector 与资产紧密关联，一个资产多个 Connector 天然由数组支持
3. ManifestRepository 已有完善的 CRUD + SQLite 索引
4. 不需要维护独立文件与 asset_id 的一致性

SQLite 索引扩展：在 `assets` 表中增加 `connector_count` 和 `connector_types` 字段，支持按 Connector 类型搜索资产。

---

## D. 坐标系与 Transform 设计

### D.1 Connector 坐标系约定

遵循 `ARCHITECTURE.md` 第 8 节的规定：

- Connector 的 `local_position` 和 `local_rotation_deg` 使用**资产局部坐标系**（与 Manifest 中的 bounds 和 source_root_transform 一致）
- Connector 框架的本地约定：**+Y 为上方向，-Z 为向外/前方方向**
- `local_rotation_deg` 定义 Connector 框架相对于资产局部坐标系的旋转

### D.2 Transform 变换链

从 Connector 局部坐标到世界坐标的变换链：

```
Connector 局部坐标
    ↓  (local_rotation_deg + local_position)
资产局部坐标
    ↓  (source_root_transform)
源文件根坐标
    ↓  (approved_normalization_transform)
归一化坐标
    ↓  (recipe placement transform)
世界坐标
```

匹配时，两个 Connector 的世界坐标必须重合（在容差范围内）。

### D.3 关键 Transform 规则

1. **Connector local_position 使用资产局部坐标系**，与 bounds 的 `reference: "asset_local"` 一致
2. **不重复应用 Transform**：Connector 的 local_position 是相对于资产局部坐标系的，不受 source_root_transform 影响
3. **匹配时计算世界坐标**：`world_pos = asset_world_transform × connector_local_position`
4. **非均匀缩放处理**：Manifest 已记录 `transform_flags.has_non_uniform_scale`，匹配时检测并报告潜在变形
5. **旋转表示**：使用 Euler 角度（degrees），与 Manifest 中所有 Transform 一致；内部计算可转换为 Quaternion 提高精度，但存储和 API 接口使用 Euler

### D.4 方向和法线

- Connector 的**法线方向** = Connector 框架的 -Z 轴方向（向外/前方）
- Connector 的**上方向** = Connector 框架的 +Y 轴方向
- 两个 Connector 匹配时，法线方向应当**相反**（一个向外，一个向内），即法线点积为 -1

### D.5 尺寸容差

| 参数 | 默认值 | 可配置 | 说明 |
|------|--------|--------|------|
| 位置容差 | 0.02 m | ✅ | Connector 世界位置距离 ≤ 此值视为重合 |
| 角度容差 | 2° | ✅ | Connector 方向偏差 ≤ 此值视为方向匹配 |
| 尺寸容差 | 0.05 m | ✅ | Connector profile 尺寸差异 ≤ 此值视为兼容 |

容差存储在 `data/config.json` 的 `connector_tolerances` 段中。

---

## E. Connector Detection 方案

### E.1 三种检测来源

#### A. 显式连接点（优先实现）

资产作者通过以下方式提供连接点：

| 来源 | 检测方式 | 实现 |
|------|----------|------|
| 命名节点 | 扫描 GLB/GLTF 节点树，查找以 `connector_` 或 `conn_` 开头的节点 | 解析节点名 + transform |
| Empty/Marker | Blender 中添加 Empty 对象作为连接标记 | 通过 GeometryAnalyzer 提取 |
| GLTF 节点 extras | glTF 规范允许节点携带 `extras` 自定义数据 | 解析 GLB JSON 中的 extras |
| 外部 Connector JSON | 资产同目录下的 `<asset_name>.connectors.json` 文件 | 文件读取 + PathPolicy 验证 |

**外部 Connector JSON 格式**：

```json
{
  "schema_version": "1.0",
  "asset_id": "asset_abc123",
  "connectors": [
    {
      "connector_id": "left_edge",
      "type": "wall_edge",
      "local_position": [-2.0, 1.5, 0.0],
      "local_rotation_deg": [0.0, -90.0, 0.0],
      "compatibility_tags": ["wall"],
      "provenance": "manual",
      "confidence": 1.0,
      "review_status": "approved"
    }
  ]
}
```

#### B. 几何推断（基础实现）

根据 Manifest 中已有的几何数据推断连接点：

| 资产类型 | 推断规则 | 输入数据 |
|----------|----------|----------|
| 墙体（wall） | 左右端面中心 = bounds.min/max 的 X 方向中点 | bounds.dimensions, classification.subcategory |
| 墙体（wall） | 顶部中心 = bounds.max.y | bounds |
| 墙体（wall） | 底部中心 = bounds.min.y | bounds |
| 地板（floor） | 四条边缘中点 | bounds.dimensions |
| 屋顶（roof） | 底部边缘 | bounds |

推断规则的输入数据全部来自 Manifest 的 `analysis.bounds` 和 `classification.subcategory`，不需要重新分析模型。

**推断规则配置**：

```json
{
  "connector_rules": {
    "wall": {
      "wall_edge": {
        "left": {"position_offset": ["min_x", "mid_y", "mid_z"], "rotation": [0, -90, 0]},
        "right": {"position_offset": ["max_x", "mid_y", "mid_z"], "rotation": [0, 90, 0]}
      },
      "wall_top": {"position_offset": ["mid_x", "max_y", "mid_z"], "rotation": [0, 0, 0]},
      "wall_bottom": {"position_offset": ["mid_x", "min_y", "mid_z"], "rotation": [180, 0, 0]}
    }
  }
}
```

#### C. AI 辅助识别（可扩展，MVP 不实现）

利用现有 AI Classifier Provider 接口模式，创建 `AIConnectorSuggester`：

- 输入：资产 thumbnail + Manifest metadata（bounds, dimensions, classification）
- 输出：候选 Connector 列表（带置信度）
- AI 结果必须带 `provenance: "ai_suggested"` 和 `review_status: "needs_review"`
- 不能未经验证直接当成确定的几何数据

MVP 阶段不实现 AI 辅助识别，但接口设计预留扩展能力。

### E.2 Detection 模块设计

```
tools/python/connector/
├── __init__.py
├── detection/
│   ├── __init__.py
│   ├── explicit.py      # 显式连接点检测（命名节点、GLTF extras、外部 JSON）
│   ├── geometric.py     # 几何推断（基于 bounds + classification）
│   └── ai_suggester.py  # AI 辅助识别（预留，MVP 不实现）
```

---

## F. Compatibility Engine 设计

### F.1 兼容性判断流程

```
输入：Connector A + Connector B
  ↓
Step 1: 类型兼容检查 → 类型是否在兼容矩阵中
  ↓
Step 2: 方向兼容检查 → 法线方向是否相反（点积 ≈ -1）
  ↓
Step 3: 尺寸兼容检查 → profile 尺寸差异是否在容差内
  ↓
Step 4: 标签兼容检查 → compatibility_tags 是否有交集
  ↓
Step 5: 占用检查 → 目标 Connector 是否已被占用
  ↓
输出：Compatible / Incompatible + 原因
```

### F.2 类型兼容矩阵

| ↓Source \ Target→ | wall_edge | wall_top | wall_bottom | door_opening | window_opening | floor_edge | roof_edge | generic_attach |
|--------------------|-----------|----------|-------------|--------------|----------------|------------|-----------|-----------------|
| **wall_edge** | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ |
| **wall_top** | ❌ | ✅ | ❌ | ❌ | ❌ | ✅ | ✅ | ✅ |
| **wall_bottom** | ❌ | ❌ | ✅ | ❌ | ❌ | ✅ | ❌ | ✅ |
| **door_opening** | ❌ | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ | ✅ |
| **window_opening** | ❌ | ❌ | ❌ | ❌ | ✅ | ❌ | ❌ | ✅ |
| **floor_edge** | ❌ | ✅ | ✅ | ❌ | ❌ | ✅ | ❌ | ✅ |
| **roof_edge** | ❌ | ✅ | ❌ | ❌ | ❌ | ❌ | ✅ | ✅ |
| **generic_attach** | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

### F.3 方向兼容判断

两个 Connector 匹配时，法线方向应当相反：

```python
# Connector A 的法线方向（世界空间）
normal_a = transform_a.basis * Vector3(0, 0, -1)  # -Z 方向
# Connector B 的法线方向（世界空间）
normal_b = transform_b.basis * Vector3(0, 0, -1)
# 法线点积应接近 -1（相反方向）
dot = normal_a.dot(normal_b)
if dot > -1 + angle_tolerance_rad:
    return Incompatible("Direction mismatch")
```

### F.4 尺寸兼容判断

```python
if connector_a.profile and connector_b.profile:
    for dim_name in ["width_m", "height_m", "depth_m"]:
        diff = abs(connector_a.profile[dim_name] - connector_b.profile[dim_name])
        if diff > size_tolerance:
            return Incompatible(f"Size mismatch: {dim_name} diff={diff}")
```

### F.5 标签兼容判断

```python
if connector_a.compatibility_tags and connector_b.compatibility_tags:
    common = set(connector_a.compatibility_tags) & set(connector_b.compatibility_tags)
    if not common:
        return Incompatible("No common compatibility tags")
```

如果任一 Connector 没有 compatibility_tags，跳过标签检查（不因缺少标签而拒绝）。

### F.6 确定性保证

兼容性判断必须是确定性的：
- 不依赖随机数
- 不依赖浮点精确比较（使用 epsilon）
- 不依赖外部状态（纯函数：输入相同 → 输出相同）

---

## G. Matching Engine 设计

### G.1 匹配算法输入输出

**输入**：
- 资产 A 的 Connector 列表（含 local_position, local_rotation_deg, type, profile, tags）
- 资产 B 的 Connector 列表
- 资产 A 的 world transform（position + rotation + scale）
- 资产 B 的 world transform（或待求解）
- 兼容规则 + 容差配置

**输出**：
```json
{
  "matches": [
    {
      "source_connector_id": "left_edge",
      "target_connector_id": "right_edge",
      "compatible": true,
      "recommended_transform": {
        "position_m": [4.0, 0.0, 0.0],
        "rotation_deg": [0.0, 0.0, 0.0],
        "scale": [1.0, 1.0, 1.0]
      },
      "match_score": 0.95,
      "match_reasons": ["type_compatible", "direction_aligned", "size_match"]
    }
  ],
  "rejected": [
    {
      "source_connector_id": "top_edge",
      "target_connector_id": "left_edge",
      "compatible": false,
      "reject_reason": "type_incompatible"
    }
  ]
}
```

### G.2 匹配算法流程

```
1. 遍历资产 A 的每个 Connector（source）
2. 遍历资产 B 的每个 Connector（target）
3. 对每对 (source, target)：
   a. 类型兼容检查
   b. 方向兼容检查（将 local 方向变换到世界空间后比较）
   c. 尺寸兼容检查
   d. 标签兼容检查
4. 如果兼容，计算推荐 Transform：
   - 将 source Connector 的世界位置与 target Connector 的世界位置对齐
   - 计算所需的资产 B 的 placement transform
5. 计算匹配评分：
   - 位置精确匹配：+0.3
   - 方向精确匹配：+0.3
   - 尺寸精确匹配：+0.2
   - 标签匹配：+0.1
   - 类型匹配（非 generic）：+0.1
6. 按评分排序候选匹配
```

### G.3 推荐 Transform 计算

给定资产 A 已放置（world_transform_a），计算资产 B 的 placement transform 使得 source Connector 与 target Connector 对齐：

```python
# source Connector 在资产 A 局部空间中的位置
source_local_pos = connector_a.local_position
# source Connector 在世界空间中的位置
source_world_pos = world_transform_a * source_local_pos

# target Connector 在资产 B 局部空间中的位置
target_local_pos = connector_b.local_position

# 资产 B 的 placement transform 使得 target Connector 世界位置 = source Connector 世界位置
# target_world_pos = placement_b * target_local_pos = source_world_pos
# placement_b.position = source_world_pos - placement_b.rotation * target_local_pos
```

### G.4 确定性保证

- 候选匹配列表按固定排序键排序：`(match_score desc, source_connector_id asc, target_connector_id asc)`
- 浮点比较使用 epsilon（位置 0.02m，角度 2°）
- 不依赖外部状态或随机数

---

## H. Validation 设计

### H.1 验证检查项

| 检查项 | 说明 | 严重级别 |
|--------|------|----------|
| 位置重合 | 两个匹配 Connector 的世界位置距离 ≤ 位置容差 | Error |
| 方向满足 | 两个匹配 Connector 的法线方向相反（点积 ≈ -1） | Error |
| 尺寸在容差内 | profile 尺寸差异 ≤ 尺寸容差 | Warning |
| 无重复占用 | 一个 Connector 不被多个匹配同时占用 | Error |
| 无明显几何穿插 | AABB 交集检查（宽相位） | Warning |
| 无孤立必需连接点 | 必需 Connector（如 wall_edge）未被匹配 | Warning |

### H.2 验证结果格式

```json
{
  "valid": true,
  "warnings": [
    {
      "code": "SIZE_TOLERANCE_EXCEEDED",
      "connector_id": "left_edge",
      "message": "Size difference 0.06m exceeds tolerance 0.05m"
    }
  ],
  "errors": [],
  "diagnostics": {
    "checked_pairs": 4,
    "passed_pairs": 3,
    "failed_pairs": 1,
    "orphaned_connectors": ["top_edge"],
    "occupied_connectors": ["left_edge", "right_edge"]
  }
}
```

### H.3 验证规则

- `valid = true` 当且仅当 `errors` 为空
- `warnings` 不影响 `valid`，但必须报告
- 允许部分连接不完整（orphaned connectors 只产生 Warning）
- 不能错误地标记为完全成功（有 Error 时 `valid` 必须为 `false`）

---

## I. Phase 4 MVP

### I.1 MVP 必须完成的闭环

| 编号 | 能力 | 说明 |
|------|------|------|
| M1 | 为一个 3D 资产定义多个 Connector | 通过 Manifest connectors 数组 |
| M2 | 从显式节点或外部 JSON 读取 Connector | 显式检测（命名节点 + 外部 JSON） |
| M3 | 为简单几何资产推断基本连接点 | 几何推断（墙体端面、顶部、底部） |
| M4 | 保存并读取 Connector 数据 | ManifestRepository CRUD |
| M5 | 判断两个 Connector 是否兼容 | Compatibility Engine |
| M6 | 计算两个资产的匹配 Transform | Matching Engine |
| M7 | 验证连接结果 | Validation Engine |
| M8 | 墙体首尾连接测试场景 | 合成测试模型 |
| M9 | 墙角连接测试场景 | 合成测试模型 |

### I.2 MVP 不包含

- AI 辅助 Connector 识别
- door_opening / window_opening 的自动推断
- Godot UI 中的 Connector 可视化
- Connector 编辑 UI
- 复杂全局建筑规划

### I.3 合成测试模型

如果项目当前资产样本不包含合适模型，建立最小合成测试模型：

- **合成墙体模型**：一个简单的长方体 GLB，尺寸 4m × 3m × 0.25m，带显式 Connector 标注
- **合成墙角模型**：一个 L 形 GLB，带显式 Connector 标注

合成测试必须明确标注为合成数据，与真实资产测试区分。

---

## J. Task 拆分及验收标准

### J.1 Task 概览

| Task | 标题 | 依赖 | 预估测试数 | 优先级 |
|------|------|------|-----------|--------|
| Task 1 | Connector Data Model + Schema 验证 | 无 | 4-6 | P0 |
| Task 2 | Connector Detection | Task 1 | 5-7 | P0 |
| Task 3 | Compatibility Engine | Task 1 | 4-6 | P0 |
| Task 4 | Matching Engine | Task 1, 3 | 5-7 | P0 |
| Task 5 | Validation + Godot Integration | Task 1-4 | 5-8 | P1 |

### J.2 Task 详细规划

#### Task 1: Connector Data Model + Schema 验证

**目标**：验证 Manifest V2 Connector Schema 可用，建立 Connector 数据管理基础设施

**输入**：Manifest V2 Schema 中已定义的 connector 结构  
**输出**：Connector 数据的创建、读取、更新、验证能力

**修改文件范围**：
- `tools/python/connector/__init__.py` — 模块初始化
- `tools/python/connector/models.py` — Connector 数据模型（Python dataclass）
- `tools/python/connector/exceptions.py` — Connector 异常体系
- `tools/python/connector/repository.py` — Connector CRUD（基于 ManifestRepository）
- `schemas/connector_external_v1.json` — 外部 Connector JSON 文件 Schema

**与现有模块的依赖**：
- `ManifestRepository` — Connector 数据存储在 Manifest 中
- `manifest_writer.py` — `validate_manifest_record` 验证 Connector 字段
- `asset_manifest_v2.json` — Connector Schema 定义

**核心测试**：
1. 创建带 Connector 的 Manifest 记录，验证 Schema 通过
2. 读取 Manifest 中的 Connector 数据
3. 更新 Connector（添加/修改/删除）
4. 外部 Connector JSON 文件读取和验证
5. 无效 Connector 数据被拒绝（重复 ID、未知类型、无效坐标）
6. 一个资产多个 Connector 管理

**验收条件**：
- Manifest V2 Connector Schema 验证通过
- Connector CRUD 操作正常
- 外部 JSON 读取正常
- P0 清零

**可延期 P1/P2**：
- P1: Connector Schema 版本独立演进（当前跟随 Manifest 版本）
- P2: SQLite 索引扩展支持 Connector 类型搜索

---

#### Task 2: Connector Detection

**目标**：实现显式连接点检测和基础几何推断

**输入**：Manifest 中的 analysis 数据（bounds, nodes, classification） + 资产源文件  
**输出**：候选 Connector 列表（带 provenance 和 confidence）

**修改文件范围**：
- `tools/python/connector/detection/__init__.py`
- `tools/python/connector/detection/explicit.py` — 显式检测（命名节点 + 外部 JSON）
- `tools/python/connector/detection/geometric.py` — 几何推断
- `tools/python/connector/detection/rules.py` — 推断规则配置

**与现有模块的依赖**：
- `GeometryAnalyzer` — 提取 nodes 数据（用于命名节点检测）
- `manifest_repository.py` — 读取 Manifest 中的 bounds 和 classification
- `path_policy.py` — 外部 Connector JSON 文件路径安全检查

**核心测试**：
1. 从 GLB 命名节点检测 Connector（节点名以 `connector_` 开头）
2. 从外部 JSON 文件读取 Connector
3. 几何推断：墙体左右端面 Connector
4. 几何推断：墙体顶部/底部 Connector
5. 几何推断：地板边缘 Connector
6. 推断结果带正确的 provenance 和 confidence
7. 无效外部 JSON 被拒绝

**验收条件**：
- 显式检测能从命名节点和外部 JSON 读取 Connector
- 几何推断能为墙体和地板生成基本 Connector
- 所有推断结果 provenance = "rule_generated"，confidence < 1.0
- P0 清零

**可延期 P1/P2**：
- P1: AI 辅助识别（接口预留，MVP 不实现）
- P1: door_opening / window_opening 自动推断
- P2: GLTF extras 解析

---

#### Task 3: Compatibility Engine

**目标**：实现连接兼容性判断机制

**输入**：两个 Connector + 容差配置  
**输出**：Compatible / Incompatible + 原因

**修改文件范围**：
- `tools/python/connector/compatibility/__init__.py`
- `tools/python/connector/compatibility/engine.py` — 兼容性判断引擎
- `tools/python/connector/compatibility/type_matrix.py` — 类型兼容矩阵

**与现有模块的依赖**：
- `connector/models.py` — Connector 数据模型
- 无其他外部依赖（纯计算模块）

**核心测试**：
1. wall_edge + wall_edge 兼容
2. wall_edge + wall_top 不兼容（类型不匹配）
3. 方向相反的 Connector 兼容
4. 方向相同的 Connector 不兼容
5. 尺寸在容差内兼容
6. 尺寸超出容差不兼容
7. generic_attach 与所有类型兼容

**验收条件**：
- 类型兼容矩阵正确
- 方向兼容判断正确（法线点积 ≈ -1）
- 尺寸容差判断正确
- 确定性：相同输入 → 相同输出
- P0 清零

**可延期 P1/P2**：
- P2: 标签权重匹配（当前只检查交集）

---

#### Task 4: Matching Engine

**目标**：实现连接点匹配算法，计算推荐 Transform

**输入**：资产 A 的 Connector 列表 + 资产 B 的 Connector 列表 + 资产 A 的 world transform  
**输出**：候选匹配列表 + 推荐 Transform + 匹配评分

**修改文件范围**：
- `tools/python/connector/matching/__init__.py`
- `tools/python/connector/matching/engine.py` — 匹配算法
- `tools/python/connector/matching/transform_solver.py` — Transform 计算

**与现有模块的依赖**：
- `connector/models.py` — Connector 数据模型
- `connector/compatibility/engine.py` — 兼容性判断
- `manifest_repository.py` — 读取资产 Connector 数据

**核心测试**：
1. 两个墙体首尾连接匹配成功
2. 墙角与墙体连接匹配成功
3. 不兼容的 Connector 被拒绝
4. 推荐 Transform 正确（位置对齐）
5. 匹配评分计算正确
6. 已占用的 Connector 不被重复匹配
7. 候选列表按评分排序

**验收条件**：
- 墙体首尾连接可正确匹配
- 墙角连接可正确匹配
- 推荐 Transform 使两个 Connector 世界位置重合
- 确定性：相同输入 → 相同输出
- P0 清零

**可延期 P1/P2**：
- P1: 多对一连接规则（如一个墙角连接两面墙）
- P2: 匹配评分权重可配置

---

#### Task 5: Validation + Godot Integration

**目标**：连接结果验证 + Godot 调用入口

**输入**：匹配结果 + 资产 placement transform  
**输出**：验证报告（valid, warnings, errors, diagnostics）

**修改文件范围**：
- `tools/python/connector/validation/__init__.py`
- `tools/python/connector/validation/engine.py` — 验证引擎
- `tools/python/connector/service.py` — 统一 Connector 服务入口
- `addons/ai3d_builder/connectors/connector_bridge.gd` — GDScript 调用桥（可选）

**与现有模块的依赖**：
- `connector/models.py` — Connector 数据模型
- `connector/matching/engine.py` — 匹配结果
- `AssetRepositoryBridge` — GDScript-Python 通信模式参考

**核心测试**：
1. 位置重合验证通过
2. 位置超出容差验证失败
3. 方向不满足验证失败
4. 重复占用验证失败
5. 孤立必需 Connector 产生 Warning
6. 端到端：检测 → 兼容 → 匹配 → 验证
7. 墙体首尾连接完整测试场景
8. 墙角连接完整测试场景

**验收条件**：
- 验证报告正确区分 valid/invalid
- Warning 和 Error 分级正确
- 端到端测试场景通过
- P0 清零

**可延期 P1/P2**：
- P1: Godot UI Connector 可视化
- P1: Connector 编辑 UI
- P2: AABB 穿插检查优化

---

## K. 风险和延期问题

| 风险 | 等级 | 影响 | 缓解措施 |
|------|------|------|----------|
| Manifest V2 Connector Schema 与实际需求不匹配 | 中 | 需修改 Schema | Task 1 先验证 Schema，发现问题及时调整 |
| 几何推断规则对非标准尺寸资产不适用 | 中 | 推断结果不准确 | 推断结果 provenance = "rule_generated"，confidence < 1.0，需人工审核 |
| 坐标系变换在 Blender→Godot 路径中出现累积误差 | 低 | 连接位置偏差 | 使用 epsilon 比较，不依赖精确浮点匹配 |
| 合成测试模型不能代表真实资产 | 中 | 测试覆盖不足 | 明确区分合成测试与真实资产测试，后续用 Quaternius Downtown City MegaKit 验证 |
| Connector 数据存储在 Manifest 中导致 Manifest 文件过大 | 低 | 性能问题 | 单个资产的 Connector 数量有限（通常 < 10），不会显著增加文件大小 |
| 非 uniform scale 导致 Connector 方向变形 | 中 | 匹配错误 | Validation 中检测非 uniform scale 并报告 Warning |

---

## L. Phase 5 Recipe / Composer 接口设计

Phase 4 必须为 Phase 5 提供稳定的数据接口，使 Phase 5 可以直接使用匹配结果。

### L.1 Phase 5 需要的 Phase 4 接口

```python
# 1. 获取资产的所有 Connector
connector_service.get_connectors(asset_id: str) -> list[Connector]

# 2. 获取已批准的 Connector
connector_service.get_approved_connectors(asset_id: str) -> list[Connector]

# 3. 匹配两个资产的 Connector
connector_service.match_connectors(
    source_asset_id: str,
    target_asset_id: str,
    source_world_transform: Transform3D
) -> MatchResult

# 4. 验证连接结果
connector_service.validate_connection(
    source_asset_id: str,
    target_asset_id: str,
    source_connector_id: str,
    target_connector_id: str,
    target_placement: Transform3D
) -> ValidationResult

# 5. 检测/生成 Connector
connector_service.detect_connectors(
    asset_id: str,
    mode: str  # "explicit", "geometric", "hybrid"
) -> list[Connector]
```

### L.2 building_recipe_v1.json 已定义的接口

Phase 5 的 Recipe 已通过 `connector_constraint` 和 `placement.mode: "connector_attach"` 定义了与 Phase 4 的接口：

```json
{
  "modules": [
    {
      "module_id": "wall_1",
      "asset_id": "asset_...",
      "placement": {
        "mode": "explicit",
        "position_m": [0.0, 0.0, 0.0],
        "rotation_deg": [0.0, 0.0, 0.0],
        "scale": [1.0, 1.0, 1.0]
      },
      "role": "wall",
      "connector_constraints": [
        {
          "source_connector_id": "right_edge",
          "target_module_id": "wall_2",
          "target_connector_id": "left_edge"
        }
      ]
    }
  ]
}
```

Phase 4 的 Matching Engine 输出的 `recommended_transform` 可直接用于 Phase 5 的 `placement` 计算。

---

## M. Mermaid 架构图

```mermaid
graph TB
    subgraph "Phase 4 — Modular Connectors"
        CS[Connector Service<br/>统一入口]
        
        subgraph "Data Model"
            CM[Connector Models]
            CR[Connector Repository<br/>基于 ManifestRepository]
        end
        
        subgraph "Detection"
            ED[Explicit Detector<br/>命名节点 + 外部 JSON]
            GD[Geometric Detector<br/>bounds + classification 推断]
            AI[AI Suggester<br/>预留，MVP 不实现]
        end
        
        subgraph "Compatibility"
            CE[Compatibility Engine]
            TM[Type Matrix]
        end
        
        subgraph "Matching"
            ME[Matching Engine]
            TS[Transform Solver]
        end
        
        subgraph "Validation"
            VE[Validation Engine]
        end
    end
    
    subgraph "Phase 3 — Existing Modules"
        MR[ManifestRepository]
        GA[GeometryAnalyzer]
        MA[Manifest V2 Schema<br/>含 connector 定义]
        CL[Classification<br/>subcategory]
    end
    
    subgraph "Phase 5 — Future"
        RC[Recipe / Composer]
        BR[building_recipe_v1.json<br/>connector_constraint]
    end
    
    subgraph "Godot UI"
        ARB[AssetRepositoryBridge]
        CB[Connector Bridge<br/>可选]
    end
    
    %% Service 入口
    CS --> CM
    CS --> CR
    CS --> ED
    CS --> GD
    CS --> CE
    CS --> ME
    CS --> VE
    
    %% Data Model 依赖
    CR --> MR
    CM --> MA
    
    %% Detection 依赖
    ED --> GA
    GD --> MR
    GD --> CL
    
    %% Compatibility 依赖
    CE --> TM
    CE --> CM
    
    %% Matching 依赖
    ME --> CE
    ME --> TS
    ME --> CM
    
    %% Validation 依赖
    VE --> ME
    VE --> CM
    
    %% Phase 5 接口
    RC --> CS
    RC --> BR
    
    %% Godot 调用
    ARB --> CS
    CB --> CS
```

---

## N. Task 1 可直接执行的开发提示词

```
Phase 4 Task 1: Connector Data Model + Schema 验证

目标：验证 Manifest V2 Connector Schema 可用，建立 Connector 数据管理基础设施。

上下文：
- asset_manifest_v2.json 已定义 connector Schema（第 573-647 行）
- ManifestRepository 已有 CRUD 操作
- manifest_writer.py 已有 validate_manifest_record
- 现有 Python 代码中没有任何 connector 实现

需要创建的文件：
1. tools/python/connector/__init__.py — 模块初始化
2. tools/python/connector/models.py — Connector 数据模型（Python dataclass）
3. tools/python/connector/exceptions.py — Connector 异常体系
4. tools/python/connector/repository.py — Connector CRUD（基于 ManifestRepository）
5. schemas/connector_external_v1.json — 外部 Connector JSON 文件 Schema

设计要求：
- Connector 数据模型严格遵循 asset_manifest_v2.json 中 $defs.connector 的定义
- Connector 数据存储在 Manifest 的 connectors 数组中，通过 ManifestRepository 管理
- 外部 Connector JSON 文件格式：{schema_version, asset_id, connectors[]}
- 异常体系：ConnectorNotFoundError, ConnectorValidationError, ConnectorDuplicateError

测试要求（4-6 项）：
1. 创建带 Connector 的 Manifest 记录，Schema 验证通过
2. 读取 Manifest 中的 Connector 数据
3. 更新 Connector（添加/修改/删除）
4. 外部 Connector JSON 文件读取和验证
5. 无效 Connector 数据被拒绝（重复 ID、未知类型）
6. 一个资产多个 Connector 管理

验收标准：
- Manifest V2 Connector Schema 验证通过
- Connector CRUD 操作正常
- 外部 JSON 读取正常
- P0 清零

遵循 docs/DEVELOPMENT_POLICY.md 的 5 步验收流程。
不修改已有业务代码。不修改已有测试。
```

---

## 附录：DEVELOPMENT_PLAN.md 差异分析

### 差异 1：Phase 4 定义

| 项 | DEVELOPMENT_PLAN.md | 本规划 | 建议 |
|----|---------------------|--------|------|
| Phase 4 名称 | "Connector system" | "Modular Connectors（3D 模块连接系统）" | 保持原名称 "Connector system"，内容以本规划为准 |
| Phase 4 定位 | 模块化构建连接器 | 3D 模块连接系统 | 一致，无冲突 |
| Task 拆分 | 未拆分（6 个 Tasks 列在同一 Phase） | 5 个 Task | 建议在 DEVELOPMENT_PLAN.md 中补充 Task 拆分参考 |

### 差异 2：ARCHITECTURE.md 第 8 节

ARCHITECTURE.md 第 8 节的 Connector system 定义与本规划完全一致，无冲突。

### 差异 3：旧报告 PHASE4_PRE_DEVELOPMENT_AUDIT.md

旧报告将 Phase 4 定义为"系统级连接器框架"（Asset Source Connector、AI Service Connector、Processing Connector），与项目原始定义偏差。旧报告需要在开头标记已被取代。

### 最小修改建议

1. `DEVELOPMENT_PLAN.md` Phase 4（第 153-183 行）：内容无需修改，但建议添加一行指向本规划文档的链接
2. `ARCHITECTURE.md` 第 8 节：无需修改
3. `PHASE4_PRE_DEVELOPMENT_AUDIT.md`：开头添加废弃标记

---

*本规划基于 2026-12-08 的代码状态和项目文档编写。后续开发中如发现与规划不符的情况，应以实际代码为准并更新本规划。*
