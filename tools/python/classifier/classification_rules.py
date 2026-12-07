"""
Phase 3 — Classification Rules

规则引擎核心：定义分类规则、匹配逻辑和置信度计算。

规则类型：
1. FilenameRule — 基于文件名关键词匹配
2. NodeNameRule — 基于节点名关键词匹配
3. MeshNameRule — 基于 mesh 名关键词匹配
4. MaterialTagRule — 基于材质名提取标签
5. DimensionRule — 基于几何尺寸辅助判断

置信度计算：
- confidence 是规则置信评分（0.0-1.0），不是 AI 概率
- 每条规则贡献一个分数，最终 confidence = min(sum(scores), 1.0)
- 低于阈值时 needs_review = true

确定性要求：
- 规则匹配顺序固定（按规则定义顺序）
- 不依赖随机数、文件扫描顺序或不稳定遍历
- 相同输入、相同规则版本必须得到相同结果
"""

import re
from typing import Dict, List, Optional, Tuple


# ============================================================================
# Rule Base Class
# ============================================================================

class ClassificationRule:
    """分类规则基类"""

    def __init__(
        self,
        name: str,
        target_category: str,
        target_subcategory: str,
        target_role: str = "none",
        score: float = 0.0,
        description: str = "",
    ):
        self.name = name
        self.target_category = target_category
        self.target_subcategory = target_subcategory
        self.target_role = target_role
        self.score = max(0.0, min(1.0, score))
        self.description = description

    def match(self, input_data: Dict) -> bool:
        """检查输入是否匹配此规则。子类必须实现。"""
        raise NotImplementedError

    def get_evidence(self, input_data: Dict) -> str:
        """返回人类可读的证据说明。子类必须实现。"""
        raise NotImplementedError


# ============================================================================
# Filename Rule
# ============================================================================

class FilenameRule(ClassificationRule):
    """基于文件名关键词匹配的规则"""

    def __init__(
        self,
        name: str,
        keywords: List[str],
        target_category: str,
        target_subcategory: str,
        target_role: str = "none",
        score: float = 0.3,
        description: str = "",
        case_sensitive: bool = False,
    ):
        super().__init__(name, target_category, target_subcategory, target_role, score, description)
        self.keywords = keywords
        self.case_sensitive = case_sensitive

    def match(self, input_data: Dict) -> bool:
        filename = input_data.get("filename", "")
        if not filename:
            return False
        search_text = filename if self.case_sensitive else filename.lower()
        for keyword in self.keywords:
            kw = keyword if self.case_sensitive else keyword.lower()
            if kw in search_text:
                return True
        return False

    def get_evidence(self, input_data: Dict) -> str:
        filename = input_data.get("filename", "")
        search_text = filename if self.case_sensitive else filename.lower()
        matched_kws = []
        for keyword in self.keywords:
            kw = keyword if self.case_sensitive else keyword.lower()
            if kw in search_text:
                matched_kws.append(keyword)
        return f"Filename '{filename}' contains keyword(s): {matched_kws}"


# ============================================================================
# Node Name Rule
# ============================================================================

class NodeNameRule(ClassificationRule):
    """基于节点名关键词匹配的规则"""

    def __init__(
        self,
        name: str,
        keywords: List[str],
        target_category: str,
        target_subcategory: str,
        target_role: str = "none",
        score: float = 0.2,
        description: str = "",
        case_sensitive: bool = False,
    ):
        super().__init__(name, target_category, target_subcategory, target_role, score, description)
        self.keywords = keywords
        self.case_sensitive = case_sensitive

    def match(self, input_data: Dict) -> bool:
        node_names = input_data.get("node_names", [])
        if not node_names:
            return False
        for node_name in node_names:
            search_text = node_name if self.case_sensitive else node_name.lower()
            for keyword in self.keywords:
                kw = keyword if self.case_sensitive else keyword.lower()
                if kw in search_text:
                    return True
        return False

    def get_evidence(self, input_data: Dict) -> str:
        node_names = input_data.get("node_names", [])
        matched = []
        for node_name in node_names:
            search_text = node_name if self.case_sensitive else node_name.lower()
            for keyword in self.keywords:
                kw = keyword if self.case_sensitive else keyword.lower()
                if kw in search_text:
                    matched.append(f"node '{node_name}' contains '{keyword}'")
        return f"Node name match: {matched}"


# ============================================================================
# Mesh Name Rule
# ============================================================================

class MeshNameRule(ClassificationRule):
    """基于 mesh 名关键词匹配的规则"""

    def __init__(
        self,
        name: str,
        keywords: List[str],
        target_category: str,
        target_subcategory: str,
        target_role: str = "none",
        score: float = 0.2,
        description: str = "",
        case_sensitive: bool = False,
    ):
        super().__init__(name, target_category, target_subcategory, target_role, score, description)
        self.keywords = keywords
        self.case_sensitive = case_sensitive

    def match(self, input_data: Dict) -> bool:
        mesh_names = input_data.get("mesh_names", [])
        if not mesh_names:
            return False
        for mesh_name in mesh_names:
            search_text = mesh_name if self.case_sensitive else mesh_name.lower()
            for keyword in self.keywords:
                kw = keyword if self.case_sensitive else keyword.lower()
                if kw in search_text:
                    return True
        return False

    def get_evidence(self, input_data: Dict) -> str:
        mesh_names = input_data.get("mesh_names", [])
        matched = []
        for mesh_name in mesh_names:
            search_text = mesh_name if self.case_sensitive else mesh_name.lower()
            for keyword in self.keywords:
                kw = keyword if self.case_sensitive else keyword.lower()
                if kw in search_text:
                    matched.append(f"mesh '{mesh_name}' contains '{keyword}'")
        return f"Mesh name match: {matched}"


# ============================================================================
# Material Tag Rule
# ============================================================================

class MaterialTagRule(ClassificationRule):
    """基于材质名提取标签的规则。不直接确定 category，而是生成 tags。"""

    def __init__(
        self,
        name: str,
        material_keywords: List[str],
        generated_tags: List[str],
        score: float = 0.1,
        description: str = "",
    ):
        super().__init__(name, "other", "unknown", "none", score, description)
        self.material_keywords = material_keywords
        self.generated_tags = generated_tags

    def match(self, input_data: Dict) -> bool:
        material_names = input_data.get("material_names", [])
        if not material_names:
            return False
        for mat_name in material_names:
            search_text = mat_name.lower()
            for keyword in self.material_keywords:
                if keyword.lower() in search_text:
                    return True
        return False

    def get_evidence(self, input_data: Dict) -> str:
        material_names = input_data.get("material_names", [])
        matched = []
        for mat_name in material_names:
            search_text = mat_name.lower()
            for keyword in self.material_keywords:
                if keyword.lower() in search_text:
                    matched.append(f"material '{mat_name}' contains '{keyword}'")
        return f"Material tag match: {matched} → tags: {self.generated_tags}"


# ============================================================================
# Dimension Rule
# ============================================================================

class DimensionRule(ClassificationRule):
    """
    基于几何尺寸辅助判断的规则。

    尺寸只能提供辅助证据，不能单独证明资产类型。
    因此 DimensionRule 的 score 默认较低（0.05-0.15）。
    """

    def __init__(
        self,
        name: str,
        dimension_test: str,
        target_category: str,
        target_subcategory: str,
        target_role: str = "none",
        score: float = 0.1,
        description: str = "",
    ):
        super().__init__(name, target_category, target_subcategory, target_role, score, description)
        self.dimension_test = dimension_test

    def _evaluate_test(self, dimensions: List[float]) -> bool:
        """
        评估尺寸测试表达式。

        支持的表达式格式：
        - "wall_like" — 高度远大于厚度（height > 2 * max(width, depth)）
        - "flat" — 厚度远小于其他两个维度
        - "tall_thin" — 高度 > 3 * max(width, depth)
        - "cube_like" — 所有维度接近相等（差异 < 20%）
        """
        if len(dimensions) < 3:
            return False

        # dimensions = [x, y, z] — 在分析坐标系中 (Z=up)
        # 但源坐标系可能是 Y=up，所以用通用逻辑
        dx, dy, dz = dimensions[0], dimensions[1], dimensions[2]
        sorted_dims = sorted([dx, dy, dz])
        smallest, middle, largest = sorted_dims[0], sorted_dims[1], sorted_dims[2]

        if self.dimension_test == "wall_like":
            # 一个维度（厚度）远小于其他两个，且另一个维度（高度）较大
            return smallest < middle * 0.5 and largest > middle * 0.8

        if self.dimension_test == "flat":
            # 一个维度远小于其他两个
            return smallest < middle * 0.3

        if self.dimension_test == "tall_thin":
            # 最大维度 > 3 * 中间维度
            return largest > middle * 3.0

        if self.dimension_test == "cube_like":
            # 所有维度接近相等
            if largest == 0:
                return False
            return (largest - smallest) / largest < 0.2

        return False

    def match(self, input_data: Dict) -> bool:
        dimensions = input_data.get("dimensions", [0.0, 0.0, 0.0])
        if not dimensions or len(dimensions) < 3:
            return False
        return self._evaluate_test(dimensions)

    def get_evidence(self, input_data: Dict) -> str:
        dimensions = input_data.get("dimensions", [0.0, 0.0, 0.0])
        return f"Dimensions {dimensions} match pattern '{self.dimension_test}'"


# ============================================================================
# Rule Engine
# ============================================================================

class ClassificationRuleEngine:
    """
    规则引擎：管理所有分类规则，执行匹配，计算置信度。

    确定性保证：
    - 规则按定义顺序执行（不依赖 Dictionary 遍历顺序）
    - 结果聚合使用确定性算法
    - 相同输入 + 相同规则集 = 相同输出
    """

    def __init__(self, rules: Optional[List[ClassificationRule]] = None):
        self.rules: List[ClassificationRule] = rules if rules is not None else []
        self._default_rules_loaded = False

    def add_rule(self, rule: ClassificationRule) -> None:
        """添加一条规则"""
        self.rules.append(rule)

    def load_default_rules(self) -> None:
        """加载默认规则集"""
        if self._default_rules_loaded:
            return
        self._default_rules_loaded = True

        # === Filename Rules (score=0.3) ===
        self.add_rule(FilenameRule(
            name="filename_wall",
            keywords=["wall", "brick", "masonry"],
            target_category="architecture",
            target_subcategory="wall",
            target_role="structural_wall_segment",
            score=0.3,
            description="Filename contains wall-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_door",
            keywords=["door", "gate", "entrance"],
            target_category="architecture",
            target_subcategory="door",
            target_role="door_module",
            score=0.3,
            description="Filename contains door-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_window",
            keywords=["window", "glass_pane"],
            target_category="architecture",
            target_subcategory="window",
            target_role="window_module",
            score=0.3,
            description="Filename contains window-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_floor",
            keywords=["floor", "ground", "pavement", "tile"],
            target_category="architecture",
            target_subcategory="floor",
            target_role="floor_module",
            score=0.3,
            description="Filename contains floor-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_roof",
            keywords=["roof", "ceiling", "canopy"],
            target_category="architecture",
            target_subcategory="roof",
            target_role="roof_module",
            score=0.3,
            description="Filename contains roof-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_stairs",
            keywords=["stair", "step", "ladder", "ramp"],
            target_category="architecture",
            target_subcategory="stairs",
            score=0.3,
            description="Filename contains stairs-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_building",
            keywords=["building", "house", "shop", "store", "office"],
            target_category="architecture",
            target_subcategory="building",
            score=0.3,
            description="Filename contains building-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_column",
            keywords=["column", "pillar", "post"],
            target_category="structural",
            target_subcategory="column",
            score=0.3,
            description="Filename contains column-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_beam",
            keywords=["beam", "girder", "truss"],
            target_category="structural",
            target_subcategory="beam",
            score=0.3,
            description="Filename contains beam-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_foundation",
            keywords=["foundation", "footing", "base"],
            target_category="structural",
            target_subcategory="foundation",
            score=0.3,
            description="Filename contains foundation-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_tree",
            keywords=["tree", "oak", "pine", "birch", "maple"],
            target_category="nature",
            target_subcategory="tree",
            score=0.3,
            description="Filename contains tree-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_rock",
            keywords=["rock", "stone", "boulder", "pebble"],
            target_category="nature",
            target_subcategory="rock",
            score=0.3,
            description="Filename contains rock-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_plant",
            keywords=["plant", "bush", "grass", "flower", "shrub", "hedge"],
            target_category="nature",
            target_subcategory="plant",
            score=0.3,
            description="Filename contains plant-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_terrain",
            keywords=["terrain", "ground", "hill", "mountain", "cliff"],
            target_category="nature",
            target_subcategory="terrain",
            score=0.3,
            description="Filename contains terrain-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_car",
            keywords=["car", "sedan", "hatchback", "suv"],
            target_category="vehicle",
            target_subcategory="car",
            score=0.3,
            description="Filename contains car-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_truck",
            keywords=["truck", "van", "lorry", "pickup"],
            target_category="vehicle",
            target_subcategory="truck",
            score=0.3,
            description="Filename contains truck-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_aircraft",
            keywords=["plane", "aircraft", "helicopter", "jet"],
            target_category="vehicle",
            target_subcategory="aircraft",
            score=0.3,
            description="Filename contains aircraft-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_human",
            keywords=["human", "person", "man", "woman", "character"],
            target_category="character",
            target_subcategory="human",
            score=0.3,
            description="Filename contains human-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_creature",
            keywords=["creature", "animal", "monster", "beast", "dog", "cat"],
            target_category="character",
            target_subcategory="creature",
            score=0.3,
            description="Filename contains creature-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_robot",
            keywords=["robot", "android", "mech", "droid"],
            target_category="character",
            target_subcategory="robot",
            score=0.3,
            description="Filename contains robot-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_road",
            keywords=["road", "street", "path", "lane", "highway"],
            target_category="environment",
            target_subcategory="road",
            target_role="road_segment",
            score=0.3,
            description="Filename contains road-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_water",
            keywords=["water", "river", "lake", "pool", "pond", "stream"],
            target_category="environment",
            target_subcategory="water",
            score=0.3,
            description="Filename contains water-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_bridge",
            keywords=["bridge", "overpass", "crossing"],
            target_category="environment",
            target_subcategory="bridge",
            score=0.3,
            description="Filename contains bridge-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_furniture",
            keywords=["chair", "table", "desk", "shelf", "cabinet", "sofa", "bed"],
            target_category="prop",
            target_subcategory="furniture",
            score=0.3,
            description="Filename contains furniture-related keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_street_furniture",
            keywords=["bollard", "bench", "planter", "lamp", "pole", "barrier",
                      "fence", "hydrant", "trash", "bin", "sign"],
            target_category="prop",
            target_subcategory="street_furniture",
            score=0.3,
            description="Filename contains street furniture keywords",
        ))
        self.add_rule(FilenameRule(
            name="filename_decoration",
            keywords=["decoration", "ornament", "statue", "sculpture", "flag",
                      "banner", "painting", "clock"],
            target_category="prop",
            target_subcategory="decoration",
            score=0.3,
            description="Filename contains decoration keywords",
        ))

        # === Node Name Rules (score=0.2) ===
        self.add_rule(NodeNameRule(
            name="node_wall",
            keywords=["wall", "brick", "masonry"],
            target_category="architecture",
            target_subcategory="wall",
            target_role="structural_wall_segment",
            score=0.2,
            description="Node name contains wall-related keywords",
        ))
        self.add_rule(NodeNameRule(
            name="node_door",
            keywords=["door", "gate"],
            target_category="architecture",
            target_subcategory="door",
            target_role="door_module",
            score=0.2,
            description="Node name contains door-related keywords",
        ))
        self.add_rule(NodeNameRule(
            name="node_window",
            keywords=["window"],
            target_category="architecture",
            target_subcategory="window",
            target_role="window_module",
            score=0.2,
            description="Node name contains window-related keywords",
        ))
        self.add_rule(NodeNameRule(
            name="node_roof",
            keywords=["roof", "ceiling"],
            target_category="architecture",
            target_subcategory="roof",
            target_role="roof_module",
            score=0.2,
            description="Node name contains roof-related keywords",
        ))
        self.add_rule(NodeNameRule(
            name="node_column",
            keywords=["column", "pillar", "post"],
            target_category="structural",
            target_subcategory="column",
            score=0.2,
            description="Node name contains column-related keywords",
        ))
        self.add_rule(NodeNameRule(
            name="node_tree",
            keywords=["tree", "trunk", "canopy", "branch"],
            target_category="nature",
            target_subcategory="tree",
            score=0.2,
            description="Node name contains tree-related keywords",
        ))
        self.add_rule(NodeNameRule(
            name="node_road",
            keywords=["road", "street", "lane"],
            target_category="environment",
            target_subcategory="road",
            target_role="road_segment",
            score=0.2,
            description="Node name contains road-related keywords",
        ))

        # === Mesh Name Rules (score=0.2) ===
        self.add_rule(MeshNameRule(
            name="mesh_wall",
            keywords=["wall", "brick", "masonry"],
            target_category="architecture",
            target_subcategory="wall",
            target_role="structural_wall_segment",
            score=0.2,
            description="Mesh name contains wall-related keywords",
        ))
        self.add_rule(MeshNameRule(
            name="mesh_door",
            keywords=["door", "gate"],
            target_category="architecture",
            target_subcategory="door",
            target_role="door_module",
            score=0.2,
            description="Mesh name contains door-related keywords",
        ))
        self.add_rule(MeshNameRule(
            name="mesh_window",
            keywords=["window"],
            target_category="architecture",
            target_subcategory="window",
            target_role="window_module",
            score=0.2,
            description="Mesh name contains window-related keywords",
        ))
        self.add_rule(MeshNameRule(
            name="mesh_roof",
            keywords=["roof", "ceiling"],
            target_category="architecture",
            target_subcategory="roof",
            target_role="roof_module",
            score=0.2,
            description="Mesh name contains roof-related keywords",
        ))
        self.add_rule(MeshNameRule(
            name="mesh_column",
            keywords=["column", "pillar"],
            target_category="structural",
            target_subcategory="column",
            score=0.2,
            description="Mesh name contains column-related keywords",
        ))
        self.add_rule(MeshNameRule(
            name="mesh_cylinder",
            keywords=["cylinder"],
            target_category="structural",
            target_subcategory="column",
            score=0.15,
            description="Mesh named 'cylinder' suggests column/pillar shape",
        ))

        # === Dimension Rules (score=0.1, 辅助证据) ===
        self.add_rule(DimensionRule(
            name="dim_wall_like",
            dimension_test="wall_like",
            target_category="architecture",
            target_subcategory="wall",
            target_role="structural_wall_segment",
            score=0.1,
            description="Dimensions suggest a wall-like shape (thin in one axis, tall in another)",
        ))
        self.add_rule(DimensionRule(
            name="dim_flat",
            dimension_test="flat",
            target_category="architecture",
            target_subcategory="floor",
            target_role="floor_module",
            score=0.1,
            description="Dimensions suggest a flat shape (floor/ground)",
        ))
        self.add_rule(DimensionRule(
            name="dim_tall_thin",
            dimension_test="tall_thin",
            target_category="structural",
            target_subcategory="column",
            score=0.1,
            description="Dimensions suggest a tall thin shape (column/pillar)",
        ))

        # === Material Tag Rules (score=0.1, 只生成 tags) ===
        self.add_rule(MaterialTagRule(
            name="mat_metal",
            material_keywords=["metal", "steel", "iron", "aluminum"],
            generated_tags=["metal"],
            score=0.1,
            description="Material name suggests metal",
        ))
        self.add_rule(MaterialTagRule(
            name="mat_wood",
            material_keywords=["wood", "timber", "plank", "oak", "pine"],
            generated_tags=["wood"],
            score=0.1,
            description="Material name suggests wood",
        ))
        self.add_rule(MaterialTagRule(
            name="mat_concrete",
            material_keywords=["concrete", "cement", "plaster"],
            generated_tags=["concrete"],
            score=0.1,
            description="Material name suggests concrete",
        ))
        self.add_rule(MaterialTagRule(
            name="mat_brick",
            material_keywords=["brick", "clay"],
            generated_tags=["brick"],
            score=0.1,
            description="Material name suggests brick",
        ))
        self.add_rule(MaterialTagRule(
            name="mat_glass",
            material_keywords=["glass", "transparent"],
            generated_tags=["glass"],
            score=0.1,
            description="Material name suggests glass",
        ))
        self.add_rule(MaterialTagRule(
            name="mat_stone",
            material_keywords=["stone", "rock", "granite", "marble"],
            generated_tags=["stone"],
            score=0.1,
            description="Material name suggests stone",
        ))
        self.add_rule(MaterialTagRule(
            name="mat_fabric",
            material_keywords=["fabric", "cloth", "textile", "canvas"],
            generated_tags=["fabric"],
            score=0.1,
            description="Material name suggests fabric",
        ))
        self.add_rule(MaterialTagRule(
            name="mat_asphalt",
            material_keywords=["asphalt", "tar", "bitumen"],
            generated_tags=["asphalt"],
            score=0.1,
            description="Material name suggests asphalt (road surface)",
        ))

    def evaluate(self, input_data: Dict) -> Dict:
        """
        执行所有规则，返回匹配结果。

        Returns:
            {
                "matched_rules": [{"rule_name": str, "score": float, "evidence": str}],
                "category_scores": {category: total_score},
                "subcategory_scores": {(category, subcategory): total_score},
                "role_scores": {role: total_score},
                "generated_tags": [str],
                "conflicts": [{"description": str}],
            }
        """
        matched_rules = []
        category_scores: Dict[str, float] = {}
        subcategory_scores: Dict[Tuple[str, str], float] = {}
        role_scores: Dict[str, float] = {}
        generated_tags: List[str] = []
        conflicts: List[Dict] = []

        # 按规则定义顺序执行（确定性保证）
        for rule in self.rules:
            if rule.match(input_data):
                evidence = rule.get_evidence(input_data)
                matched_rules.append({
                    "rule_name": rule.name,
                    "score": rule.score,
                    "target_category": rule.target_category,
                    "target_subcategory": rule.target_subcategory,
                    "target_role": rule.target_role,
                    "evidence": evidence,
                })

                # 累加分类分数（MaterialTagRule 不贡献分类分数）
                if not isinstance(rule, MaterialTagRule):
                    cat_key = rule.target_category
                    category_scores[cat_key] = category_scores.get(cat_key, 0.0) + rule.score

                    sub_key = (rule.target_category, rule.target_subcategory)
                    subcategory_scores[sub_key] = subcategory_scores.get(sub_key, 0.0) + rule.score

                    if rule.target_role != "none":
                        role_scores[rule.target_role] = role_scores.get(rule.target_role, 0.0) + rule.score

                # MaterialTagRule 生成 tags
                if isinstance(rule, MaterialTagRule):
                    for tag in rule.generated_tags:
                        if tag not in generated_tags:
                            generated_tags.append(tag)

        # 检测冲突：多个不同 category 都有分数
        if len(category_scores) > 1:
            top_cats = sorted(category_scores.items(), key=lambda x: -x[1])
            if top_cats[0][1] > 0 and top_cats[1][1] > 0:
                conflicts.append({
                    "description": (
                        f"Multiple categories have scores: "
                        f"{[(c, round(s, 2)) for c, s in top_cats]}"
                    ),
                })

        # 检测冲突：同一 category 下多个 subcategory 都有分数
        subcat_by_category: Dict[str, Dict[str, float]] = {}
        for (cat, sub), score in subcategory_scores.items():
            if cat not in subcat_by_category:
                subcat_by_category[cat] = {}
            subcat_by_category[cat][sub] = score
        for cat, subs in subcat_by_category.items():
            if len(subs) > 1:
                top_subs = sorted(subs.items(), key=lambda x: -x[1])
                if top_subs[0][1] > 0 and top_subs[1][1] > 0:
                    conflicts.append({
                        "description": (
                            f"Multiple subcategories under '{cat}' have scores: "
                            f"{[(s, round(sc, 2)) for s, sc in top_subs]}"
                        ),
                    })

        return {
            "matched_rules": matched_rules,
            "category_scores": category_scores,
            "subcategory_scores": subcategory_scores,
            "role_scores": role_scores,
            "generated_tags": generated_tags,
            "conflicts": conflicts,
        }