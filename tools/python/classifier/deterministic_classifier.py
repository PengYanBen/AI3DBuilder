"""
Phase 3 — Deterministic Classifier

确定性分类器：基于规则引擎对资产进行分类。

核心特性：
- 确定性：相同输入 + 相同规则版本 = 相同输出
- 可解释性：每条匹配规则都记录在 matched_rules 中
- 置信度：confidence 是规则置信评分（0.0-1.0），不是 AI 概率
- 保守性：证据不足时返回 other.unknown，needs_review=true
- 冲突检测：多条规则指向不同分类时记录冲突证据

输入数据结构：
    {
        "filename": str,           # 资产文件名
        "node_names": [str],       # 所有节点名列表
        "mesh_names": [str],       # 所有 mesh 名列表
        "material_names": [str],   # 所有材质名列表
        "dimensions": [float, float, float],  # 尺寸 [x, y, z]
        "mesh_count": int,         # mesh 数量
        "bounds": {min, max},      # 边界信息（可选）
    }
"""

import os
import sys
from typing import Dict, List, Optional

# 确保可以导入同目录下的模块
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from classification_result import ClassificationResult
from classification_rules import ClassificationRuleEngine


CLASSIFIER_NAME = "deterministic"
CLASSIFIER_VERSION = "1.0.0"

# 默认置信度阈值：低于此值时 needs_review=true
DEFAULT_CONFIDENCE_THRESHOLD = 0.3


class DeterministicClassifier:
    """
    确定性分类器。

    用法：
        classifier = DeterministicClassifier()
        result = classifier.classify({
            "filename": "Brick_Wall_01.glb",
            "node_names": ["Wall"],
            "mesh_names": ["WallMesh"],
            "material_names": ["BrickMaterial"],
            "dimensions": [4.0, 0.2, 3.0],
            "mesh_count": 1,
        })
        print(result.category, result.subcategory, result.confidence)
    """

    def __init__(
        self,
        confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
        rule_engine: Optional[ClassificationRuleEngine] = None,
    ):
        self.confidence_threshold = confidence_threshold
        if rule_engine is not None:
            self.rule_engine = rule_engine
        else:
            self.rule_engine = ClassificationRuleEngine()
            self.rule_engine.load_default_rules()

    def classify(self, input_data: Dict) -> ClassificationResult:
        """
        对输入数据进行分类。

        Args:
            input_data: 包含 filename, node_names, mesh_names,
                        material_names, dimensions, mesh_count 的字典

        Returns:
            ClassificationResult
        """
        # 执行规则引擎
        eval_result = self.rule_engine.evaluate(input_data)

        matched_rules = eval_result["matched_rules"]
        category_scores = eval_result["category_scores"]
        subcategory_scores = eval_result["subcategory_scores"]
        role_scores = eval_result["role_scores"]
        generated_tags = eval_result["generated_tags"]
        conflicts = eval_result["conflicts"]

        # 如果没有匹配任何规则，返回 other.unknown
        if not matched_rules:
            return ClassificationResult(
                category="other",
                subcategory="unknown",
                role="none",
                tags=generated_tags,
                facade_orientation="unknown",
                confidence=0.0,
                matched_rules=[],
                needs_review=True,
                classifier_name=CLASSIFIER_NAME,
                classifier_version=CLASSIFIER_VERSION,
                provenance="rules",
                evidence=["No rules matched, defaulting to other.unknown"],
                conflicts=[],
            )

        # 如果没有匹配任何分类规则（只有 MaterialTagRule 或无匹配），返回 other.unknown
        if not category_scores:
            return ClassificationResult(
                category="other",
                subcategory="unknown",
                role="none",
                tags=generated_tags,
                facade_orientation="unknown",
                confidence=0.0,
                matched_rules=matched_rules,
                needs_review=True,
                classifier_name=CLASSIFIER_NAME,
                classifier_version=CLASSIFIER_VERSION,
                provenance="rules",
                evidence=[mr["evidence"] for mr in matched_rules]
                          + ["No category rules matched, defaulting to other.unknown"],
                conflicts=conflicts,
            )

        # 选择得分最高的 category
        # 按 score 降序排序，相同 score 时按 category 名字母序（确定性保证）
        sorted_cats = sorted(
            category_scores.items(),
            key=lambda x: (-x[1], x[0])
        )
        best_category = sorted_cats[0][0]
        best_category_score = sorted_cats[0][1]

        # 选择得分最高的 subcategory（在 best_category 下）
        best_subcategory = "unknown"
        best_subcategory_score = 0.0
        for (cat, sub), score in sorted(
            subcategory_scores.items(),
            key=lambda x: (-x[1], x[0])
        ):
            if cat == best_category:
                best_subcategory = sub
                best_subcategory_score = score
                break

        # 选择得分最高的 role（在 best_category 下适用）
        best_role = "none"
        best_role_score = 0.0
        for role, score in sorted(
            role_scores.items(),
            key=lambda x: (-x[1], x[0])
        ):
            best_role = role
            best_role_score = score
            break

        # 计算 confidence
        # confidence = min(best_subcategory_score, 1.0)
        # 这是规则置信评分，不是 AI 概率
        confidence = min(best_subcategory_score, 1.0)

        # 如果有冲突，降低 confidence
        if conflicts:
            confidence = confidence * 0.7  # 冲突时 confidence 打 7 折

        # needs_review 判断
        needs_review = confidence < self.confidence_threshold

        # 如果有冲突，强制 needs_review
        if conflicts:
            needs_review = True

        # 收集证据
        evidence = []
        for mr in matched_rules:
            evidence.append(mr["evidence"])
        for conflict in conflicts:
            evidence.append(f"CONFLICT: {conflict['description']}")

        return ClassificationResult(
            category=best_category,
            subcategory=best_subcategory,
            role=best_role,
            tags=generated_tags,
            facade_orientation="unknown",  # 确定性分类器无法判断朝向
            confidence=confidence,
            matched_rules=matched_rules,
            needs_review=needs_review,
            classifier_name=CLASSIFIER_NAME,
            classifier_version=CLASSIFIER_VERSION,
            provenance="rules",
            evidence=evidence,
            conflicts=conflicts,
        )

    def classify_from_manifest(self, manifest: Dict) -> ClassificationResult:
        """
        从 Manifest JSON 记录中提取输入数据并分类。

        Args:
            manifest: 完整的 Manifest JSON 字典

        Returns:
            ClassificationResult
        """
        source = manifest.get("source", {})
        analysis = manifest.get("analysis", {})
        bounds = analysis.get("bounds", {})
        nodes = analysis.get("nodes", [])
        materials = analysis.get("materials", [])

        filename = os.path.basename(source.get("relative_path", ""))
        node_names = [n.get("node_path", "") for n in nodes if isinstance(n, dict)]
        mesh_names = [n.get("mesh_name", "") for n in nodes
                      if isinstance(n, dict) and n.get("mesh_name")]
        material_names = [m.get("material_name", "") for m in materials
                          if isinstance(m, dict)]
        dimensions = bounds.get("dimensions", [0.0, 0.0, 0.0])
        mesh_count = analysis.get("mesh_count", 0)

        input_data = {
            "filename": filename,
            "node_names": node_names,
            "mesh_names": mesh_names,
            "material_names": material_names,
            "dimensions": dimensions,
            "mesh_count": mesh_count,
            "bounds": bounds,
        }

        return self.classify(input_data)