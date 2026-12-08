"""
P1.6 Asset Manifest - 严格遵守 schemas/asset_manifest_v1.json

提取数据和人工标注必须分开保存。
"""

import hashlib
import json
import math
import os
import re
from datetime import datetime, timezone
from typing import Dict, Optional


MANIFEST_SCHEMA_VERSION = "2.0"


class ManifestError(Exception):
    """Manifest 写入/验证失败异常"""
    pass


def generate_asset_id(library_id: str, relative_path: str, sha256: str) -> str:
    """
    生成稳定的 asset_id。

    基于 library_id、relative_path 和 sha256 的组合。
    """
    raw = f"{library_id}:{relative_path}:{sha256[:16]}"
    # 生成符合 schema pattern 的 ID
    h = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"asset_{h}"


def compute_sha256(file_path: str) -> str:
    """计算文件的 SHA-256 哈希"""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def create_manifest_record(
    library_id: str,
    relative_path: str,
    extension: str,
    sha256: str,
    file_size_bytes: int,
    analysis_result: Dict,
    thumbnail_result: Optional[Dict] = None,
    godot_import_path: Optional[str] = None,
    project_dir: Optional[str] = None,
    settings_hash: Optional[str] = None,
) -> Dict:
    """
    创建符合 asset_manifest_v1.json schema 的 manifest 记录。

    提取数据放在 analysis/classification 中，人工标注放在 annotations 中。
    """
    asset_id = generate_asset_id(library_id, relative_path, sha256)

    # 构建分析部分
    analysis = {
        "status": analysis_result.get("status", "pending"),
        "analyzer_version": analysis_result.get("analyzer_version", "1.0.0"),
        "coordinate_frame": analysis_result.get("coordinate_frame", {
            "up_axis": "+Z",
            "forward_axis": "-Y",
            "unit": "meter",
            "bounds_reference": "asset_local"
        }),
        "source_root_transform": analysis_result.get("source_root_transform", {
            "position": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0]
        }),
        "bounds": analysis_result.get("bounds", {
            "min": [0.0, 0.0, 0.0],
            "max": [0.0, 0.0, 0.0],
            "dimensions": [0.0, 0.0, 0.0]
        }),
        "mesh_count": analysis_result.get("mesh_count", 0),
        "node_count": analysis_result.get("node_count", 0),
        "collision_node_count": analysis_result.get("collision_node_count", 0),
        "nodes": analysis_result.get("nodes", []),
        "materials": analysis_result.get("materials", []),
        "warnings": analysis_result.get("warnings", []),
    }

    # Part C: 保留源 GLB 材质数据（Blender 导入可能丢失透明度信息）
    if "source_materials" in analysis_result:
        analysis["source_materials"] = analysis_result["source_materials"]

    if "blender_version" in analysis_result:
        analysis["blender_version"] = analysis_result["blender_version"]

    if "godot_version" in analysis_result:
        analysis["godot_version"] = analysis_result["godot_version"]

    # D9: 存储分析设置哈希，用于增量扫描检测设置变更
    if settings_hash:
        analysis["settings_hash"] = settings_hash

    # 缩略图信息
    if thumbnail_result and thumbnail_result.get("rendered", False):
        thumbnails = thumbnail_result.get("thumbnails", {})
        # 使用第一个可用的缩略图路径作为主路径
        primary_path = None
        for key in ["perspective", "front", "side", "top"]:
            if key in thumbnails:
                primary_path = thumbnails[key]
                break
        # D8: 将绝对路径转换为 res:// 格式
        if primary_path and project_dir:
            try:
                rel = os.path.relpath(primary_path, project_dir)
                primary_path = "res://" + rel.replace("\\", "/")
            except ValueError:
                pass  # 路径不在项目目录下，保持原样
        analysis["thumbnail"] = {
            "project_relative_path": primary_path or "",
            "status": "available" if primary_path else "unavailable",
            "camera_profile": thumbnail_result.get("camera_profile", "four_view_ortho")
        }
    else:
        analysis["thumbnail"] = {
            "status": "unavailable",
            "camera_profile": "four_view_ortho"
        }

    # 构建分类部分（默认未分类，使用 Taxonomy v1.0 合法值）
    classification = {
        "category": "other",
        "subcategory": "unknown",
        "role": "none",
        "tags": [],
        "facade_orientation": "unknown",
        "confidence": 0.0,
        "provenance": "unknown",
        "evidence": [],
        "needs_review": True,
        "classifier_name": "",
        "classifier_version": "",
        "matched_rules": [],
        "conflicts": [],
    }

    # 构建审查部分
    review = {
        "status": "unreviewed"
    }

    # 构建源信息
    source = {
        "library_id": library_id,
        "relative_path": relative_path,
        "extension": extension,
        "sha256": sha256,
        "file_size_bytes": file_size_bytes,
    }

    if godot_import_path:
        source["imported_resource_path"] = godot_import_path

    # 构建完整记录
    record = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "asset_id": asset_id,
        "source": source,
        "analysis": analysis,
        "classification": classification,
        "review": review,
        "annotations": {}  # 人工标注，与提取数据分开
    }

    return record


def save_manifest(record: Dict, output_path: str) -> str:
    """保存 manifest 记录到 JSON 文件"""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2, ensure_ascii=False)
    return output_path


def load_manifest(path: str) -> Dict:
    """加载 manifest 记录"""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def validate_manifest_record(record: Dict) -> bool:
    """
    验证 manifest 记录是否符合 schema 的基本要求。
    不使用 jsonschema 库，手动验证关键字段。
    支持 v1.0 和 v2.0 schema_version。
    """
    required_top = ["schema_version", "asset_id", "source", "analysis",
                    "classification", "review"]
    for key in required_top:
        if key not in record:
            raise ManifestError(f"Missing required field: {key}")

    sv = record["schema_version"]
    if sv not in ("1.0", "2.0"):
        raise ManifestError(f"Invalid schema_version: {sv}")

    # 验证 asset_id 格式
    if not re.match(r"^[a-zA-Z0-9][a-zA-Z0-9._:-]*$", record["asset_id"]):
        raise ManifestError(f"Invalid asset_id format: {record['asset_id']}")

    # 验证 source
    source = record["source"]
    for key in ["library_id", "relative_path", "extension", "sha256"]:
        if key not in source:
            raise ManifestError(f"Missing source field: {key}")

    if not re.match(r"^[a-fA-F0-9]{64}$", source["sha256"]):
        raise ManifestError(f"Invalid sha256 format")

    # 验证 analysis
    analysis = record["analysis"]
    for key in ["status", "analyzer_version", "coordinate_frame",
                "source_root_transform", "bounds"]:
        if key not in analysis:
            raise ManifestError(f"Missing analysis field: {key}")

    # 验证 classification
    classification = record["classification"]
    for key in ["category", "subcategory", "confidence", "provenance",
                "needs_review"]:
        if key not in classification:
            raise ManifestError(f"Missing classification field: {key}")

    # v2.0 额外验证：category 必须是 Taxonomy v1.0 合法值
    if sv == "2.0":
        valid_categories = {
            "architecture", "structural", "prop", "nature",
            "vehicle", "character", "environment", "other",
        }
        if classification["category"] not in valid_categories:
            raise ManifestError(
                f"Invalid category '{classification['category']}' for v2.0. "
                f"Valid: {sorted(valid_categories)}"
            )

        # unknown subcategory 只允许 other category
        if (classification["subcategory"] == "unknown"
                and classification["category"] != "other"):
            raise ManifestError(
                f"'unknown' subcategory only valid for 'other' category, "
                f"not '{classification['category']}'"
            )

        valid_provenances = {"rules", "ai", "hybrid", "human", "unknown"}
        if classification["provenance"] not in valid_provenances:
            raise ManifestError(
                f"Invalid provenance '{classification['provenance']}'. "
                f"Valid: {sorted(valid_provenances)}"
            )

    # 验证 review
    review = record["review"]
    if "status" not in review:
        raise ManifestError("Missing review.status")

    # 验证 connectors（如果存在）— 与 asset_manifest_v2.json $defs.connector 一致
    if "connectors" in record:
        connectors = record["connectors"]
        if not isinstance(connectors, list):
            raise ManifestError("connectors must be an array")
        # Connector 字段定义（与 $defs.connector 对齐）
        _conn_allowed_keys = {
            "connector_id", "type", "local_position", "local_rotation_deg",
            "provenance", "confidence", "review_status",
            "compatibility_tags", "profile", "notes",
        }
        _conn_valid_types = {"wall_edge", "wall_top", "wall_bottom",
                             "door_opening", "window_opening", "floor_edge",
                             "roof_edge", "road_edge", "generic_attach"}
        _conn_valid_provenances = {"manual", "rule_generated", "ai_suggested"}
        _conn_valid_review_statuses = {"unreviewed", "needs_review",
                                       "approved", "rejected"}
        _conn_valid_profile_keys = {"width_m", "height_m", "depth_m"}
        for i, conn in enumerate(connectors):
            if not isinstance(conn, dict):
                raise ManifestError(f"connectors[{i}] must be an object")
            # additionalProperties: false
            unknown = set(conn.keys()) - _conn_allowed_keys
            if unknown:
                raise ManifestError(
                    f"connectors[{i}] unknown fields: {sorted(unknown)}"
                )
            # required 字段
            for req_field in ["connector_id", "type", "local_position",
                              "local_rotation_deg", "provenance", "confidence",
                              "review_status"]:
                if req_field not in conn:
                    raise ManifestError(
                        f"connectors[{i}] missing required field: {req_field}"
                    )
            # type 枚举
            if conn["type"] not in _conn_valid_types:
                raise ManifestError(
                    f"connectors[{i}] invalid type: {conn['type']}"
                )
            # provenance 枚举
            if conn["provenance"] not in _conn_valid_provenances:
                raise ManifestError(
                    f"connectors[{i}] invalid provenance: {conn['provenance']}"
                )
            # review_status 枚举
            if conn["review_status"] not in _conn_valid_review_statuses:
                raise ManifestError(
                    f"connectors[{i}] invalid review_status: {conn['review_status']}"
                )
            # confidence — 拒绝 bool/NaN/Infinity + 范围 [0,1]
            conf = conn["confidence"]
            if isinstance(conf, bool) or not isinstance(conf, (int, float)):
                raise ManifestError(
                    f"connectors[{i}] confidence must be number, got: {conf}"
                )
            if isinstance(conf, float) and not math.isfinite(conf):
                raise ManifestError(
                    f"connectors[{i}] confidence must be finite, got: {conf}"
                )
            if conf < 0 or conf > 1:
                raise ManifestError(
                    f"connectors[{i}] confidence must be 0-1, got: {conf}"
                )
            # connector_id 长度
            cid = conn["connector_id"]
            if not isinstance(cid, str) or len(cid) < 1 or len(cid) > 100:
                raise ManifestError(
                    f"connectors[{i}] connector_id must be 1-100 chars"
                )
            # local_position / local_rotation_deg — 3 元素数组 + 元素是 number
            for vec_field in ["local_position", "local_rotation_deg"]:
                vec = conn[vec_field]
                if not isinstance(vec, list) or len(vec) != 3:
                    raise ManifestError(
                        f"connectors[{i}] {vec_field} must be array of 3 numbers"
                    )
                for v in vec:
                    if isinstance(v, bool) or not isinstance(v, (int, float)):
                        raise ManifestError(
                            f"connectors[{i}] {vec_field} elements must be numbers"
                        )
                    if isinstance(v, float) and not math.isfinite(v):
                        raise ManifestError(
                            f"connectors[{i}] {vec_field} elements must be finite"
                        )
            # compatibility_tags（可选）— array of unique strings
            tags = conn.get("compatibility_tags")
            if tags is not None:
                if not isinstance(tags, list):
                    raise ManifestError(
                        f"connectors[{i}] compatibility_tags must be array"
                    )
                for t in tags:
                    if not isinstance(t, str):
                        raise ManifestError(
                            f"connectors[{i}] compatibility_tags elements must be strings"
                        )
                if len(tags) != len(set(tags)):
                    raise ManifestError(
                        f"connectors[{i}] compatibility_tags must be unique"
                    )
            # profile（可选）— additionalProperties:false + exclusiveMinimum:0
            profile = conn.get("profile")
            if profile is not None:
                if not isinstance(profile, dict):
                    raise ManifestError(
                        f"connectors[{i}] profile must be object"
                    )
                unknown_profile = set(profile.keys()) - _conn_valid_profile_keys
                if unknown_profile:
                    raise ManifestError(
                        f"connectors[{i}] profile unknown keys: {sorted(unknown_profile)}"
                    )
                for pk in _conn_valid_profile_keys:
                    if pk in profile:
                        pv = profile[pk]
                        if isinstance(pv, bool) or not isinstance(pv, (int, float)):
                            raise ManifestError(
                                f"connectors[{i}] profile.{pk} must be number"
                            )
                        if isinstance(pv, float) and not math.isfinite(pv):
                            raise ManifestError(
                                f"connectors[{i}] profile.{pk} must be finite"
                            )
                        if pv <= 0:
                            raise ManifestError(
                                f"connectors[{i}] profile.{pk} must be > 0"
                            )
            # notes（可选）— maxLength 1000
            notes = conn.get("notes")
            if notes is not None:
                if not isinstance(notes, str):
                    raise ManifestError(
                        f"connectors[{i}] notes must be string"
                    )
                if len(notes) > 1000:
                    raise ManifestError(
                        f"connectors[{i}] notes must be <= 1000 chars"
                    )

    return True
