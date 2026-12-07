"""
Phase 3 Task 4 — AI Classification Request Builder

从现有 Manifest 构建 AIClassificationRequest。

要求：
1. 读取真实 Manifest 字段
2. 处理字段缺失
3. 不修改 Manifest
4. 不把未知字段编造为默认测量值
5. dimensions 和 bounds 必须来自实际分析结果
6. 保留 asset_id 和 asset_key
7. 支持 deterministic_result
8. 支持可选图片引用
9. 记录输入数据来源
10. 对过大的 node_names 等设置截断策略并记录 warnings
"""

import os
import sys
from typing import Dict, List, Optional, Tuple

# 添加 tools/python 到路径以导入 database 模块
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../..")
from database import generate_asset_key

from .models import AIClassificationRequest, ImageInput


# 截断限制
MAX_NODE_NAMES = 200
MAX_MESH_NAMES = 200
MAX_MATERIAL_NAMES = 100


class AIClassificationRequestBuilder:
    """
    AI 分类请求构建器。

    用法：
        builder = AIClassificationRequestBuilder()
        request = builder.build(manifest, deterministic_result=result_dict)
    """

    def __init__(
        self,
        taxonomy_version: str = "1.0",
        max_node_names: int = MAX_NODE_NAMES,
        max_mesh_names: int = MAX_MESH_NAMES,
        max_material_names: int = MAX_MATERIAL_NAMES,
    ):
        self.taxonomy_version = taxonomy_version
        self.max_node_names = max_node_names
        self.max_mesh_names = max_mesh_names
        self.max_material_names = max_material_names

    def build(
        self,
        manifest: Dict,
        deterministic_result: Optional[Dict] = None,
        image_inputs: Optional[Tuple[ImageInput, ...]] = None,
    ) -> AIClassificationRequest:
        """
        从 Manifest 构建 AIClassificationRequest。

        Args:
            manifest: 完整的 Manifest JSON 字典
            deterministic_result: 确定性分类器结果字典（可选）
            image_inputs: 图片输入引用列表（可选）

        Returns:
            AIClassificationRequest
        """
        source = manifest.get("source", {})
        analysis = manifest.get("analysis", {})
        bounds = analysis.get("bounds", {})
        nodes = analysis.get("nodes", [])
        materials = analysis.get("materials", [])
        classification = manifest.get("classification", {})

        asset_id = manifest.get("asset_id", "")
        library_id = source.get("library_id", "")
        relative_path = source.get("relative_path", "")
        asset_key = generate_asset_key(library_id, relative_path)

        asset_name = os.path.basename(relative_path)
        source_format = source.get("extension", "")

        # 提取 node_names
        node_names = []
        for n in nodes:
            if isinstance(n, dict):
                name = n.get("node_path", "")
                if name:
                    node_names.append(name)

        # 提取 mesh_names
        mesh_names = []
        for n in nodes:
            if isinstance(n, dict):
                name = n.get("mesh_name", "")
                if name:
                    mesh_names.append(name)

        # 提取 material_names
        material_names = []
        for m in materials:
            if isinstance(m, dict):
                name = m.get("material_name", "")
                if name:
                    material_names.append(name)

        # 截断处理
        warnings = []
        if len(node_names) > self.max_node_names:
            warnings.append(
                f"node_names truncated from {len(node_names)} "
                f"to {self.max_node_names}"
            )
            node_names = node_names[: self.max_node_names]

        if len(mesh_names) > self.max_mesh_names:
            warnings.append(
                f"mesh_names truncated from {len(mesh_names)} "
                f"to {self.max_mesh_names}"
            )
            mesh_names = mesh_names[: self.max_mesh_names]

        if len(material_names) > self.max_material_names:
            warnings.append(
                f"material_names truncated from {len(material_names)} "
                f"to {self.max_material_names}"
            )
            material_names = material_names[: self.max_material_names]

        # dimensions 和 bounds 来自实际分析
        dimensions = {}
        dims = bounds.get("dimensions", [])
        if dims and len(dims) >= 3:
            dimensions = {
                "x": float(dims[0]),
                "y": float(dims[1]),
                "z": float(dims[2]),
            }

        bounds_dict = {}
        min_vals = bounds.get("min", [])
        max_vals = bounds.get("max", [])
        if min_vals and len(min_vals) >= 3:
            bounds_dict["min"] = [float(v) for v in min_vals[:3]]
        if max_vals and len(max_vals) >= 3:
            bounds_dict["max"] = [float(v) for v in max_vals[:3]]
        if dimensions:
            bounds_dict["dimensions"] = dims

        mesh_count = analysis.get("mesh_count", 0)
        node_count = analysis.get("node_count", len(nodes))

        # existing_classification
        existing_classification = None
        if classification:
            existing_classification = {
                "category": classification.get("category", ""),
                "subcategory": classification.get("subcategory", ""),
                "provenance": classification.get("provenance", ""),
                "confidence": classification.get("confidence", 0.0),
            }

        # deterministic_result 转为 dict
        det_result_dict = None
        if deterministic_result is not None:
            if hasattr(deterministic_result, "to_dict"):
                det_result_dict = deterministic_result.to_dict()
            elif isinstance(deterministic_result, dict):
                det_result_dict = deterministic_result

        # image_inputs
        if image_inputs is None:
            image_inputs = ()

        # metadata
        metadata = {
            "builder_version": "1.0",
            "source": "manifest",
            "warnings": warnings,
        }

        return AIClassificationRequest.create(
            asset_id=asset_id,
            asset_key=asset_key,
            taxonomy_version=self.taxonomy_version,
            asset_name=asset_name,
            source_format=source_format,
            node_names=tuple(node_names),
            mesh_names=tuple(mesh_names),
            material_names=tuple(material_names),
            dimensions=dimensions,
            bounds=bounds_dict,
            mesh_count=mesh_count,
            node_count=node_count,
            existing_classification=existing_classification,
            deterministic_result=det_result_dict,
            image_inputs=image_inputs,
            metadata=metadata,
        )
