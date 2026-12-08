"""
Phase 4 — Connector Repository

基于 ManifestRepository 的 Connector CRUD 操作。
Connector 数据存储在 Manifest 的 connectors 数组中。

Manifest JSON 是权威源，SQLite 是搜索索引（Phase 4 Task 1 不扩展 SQLite）。
"""

import json
import math
import os
from typing import Dict, List, Optional

from connector.exceptions import (
    ConnectorDuplicateError,
    ConnectorNotFoundError,
    ConnectorValidationError,
)
from connector.models import Connector, ConnectorType, Provenance, ReviewStatus
from manifest_repository import ManifestRepository
from manifest_writer import load_manifest


# ============================================================================
# Connector 验证
# ============================================================================

def _validate_number(value, field_name: str) -> None:
    """
    验证值是合法 JSON Schema number（拒绝 bool、NaN、Infinity）。

    JSON Schema type:number 不接受布尔值（Python 中 isinstance(True, int)
    返回 True，需要显式排除），也不接受 NaN/Infinity（JSON 标准不支持）。

    Raises:
        ConnectorValidationError
    """
    if isinstance(value, bool):
        raise ConnectorValidationError(
            f"{field_name} must be number, got boolean: {value}",
            field=field_name,
        )
    if not isinstance(value, (int, float)):
        raise ConnectorValidationError(
            f"{field_name} must be number, got: {value}",
            field=field_name,
        )
    if isinstance(value, float) and not math.isfinite(value):
        raise ConnectorValidationError(
            f"{field_name} must be finite number, got: {value}",
            field=field_name,
        )


def validate_connector_data(data: Dict) -> None:
    """
    验证 Connector 数据字典是否符合 asset_manifest_v2.json $defs.connector 定义。

    验证规则与 Schema 一致：
    - additionalProperties: false — 不允许 Schema 未定义的字段
    - required: connector_id, type, local_position, local_rotation_deg,
      provenance, confidence, review_status
    - connector_id: string, minLength 1, maxLength 100
    - type: enum (9 种)
    - local_position: array of 3 numbers
    - local_rotation_deg: array of 3 numbers
    - compatibility_tags: array of unique strings (optional)
    - profile: object with width_m/height_m/depth_m, exclusiveMinimum 0 (optional)
    - provenance: enum (3 种)
    - confidence: number, 0-1
    - review_status: enum (4 种)
    - notes: string, maxLength 1000 (optional)

    Raises:
        ConnectorValidationError: 验证失败
    """
    # additionalProperties: false — 检查未知字段
    allowed_keys = {
        "connector_id", "type", "local_position", "local_rotation_deg",
        "provenance", "confidence", "review_status",
        "compatibility_tags", "profile", "notes",
    }
    unknown_keys = set(data.keys()) - allowed_keys
    if unknown_keys:
        raise ConnectorValidationError(
            f"Unknown fields not allowed (additionalProperties: false): "
            f"{sorted(unknown_keys)}. Valid fields: {sorted(allowed_keys)}",
            field=sorted(unknown_keys)[0],
        )

    # Required 字段
    required = [
        "connector_id", "type", "local_position", "local_rotation_deg",
        "provenance", "confidence", "review_status",
    ]
    for key in required:
        if key not in data:
            raise ConnectorValidationError(
                f"Missing required field: {key}", field=key
            )

    # connector_id
    cid = data["connector_id"]
    if not isinstance(cid, str) or len(cid) < 1 or len(cid) > 100:
        raise ConnectorValidationError(
            f"connector_id must be string of 1-100 chars, got: '{cid}'",
            field="connector_id",
        )

    # type
    if data["type"] not in ConnectorType.ALL:
        raise ConnectorValidationError(
            f"Invalid type '{data['type']}'. Valid: {sorted(ConnectorType.ALL)}",
            field="type",
        )

    # local_position
    lp = data["local_position"]
    if not isinstance(lp, list) or len(lp) != 3:
        raise ConnectorValidationError(
            f"local_position must be array of 3 numbers, got: {lp}",
            field="local_position",
        )
    for v in lp:
        _validate_number(v, "local_position")

    # local_rotation_deg — Schema 仅要求 array of 3 numbers，无范围限制
    lr = data["local_rotation_deg"]
    if not isinstance(lr, list) or len(lr) != 3:
        raise ConnectorValidationError(
            f"local_rotation_deg must be array of 3 numbers, got: {lr}",
            field="local_rotation_deg",
        )
    for v in lr:
        _validate_number(v, "local_rotation_deg")

    # provenance
    if data["provenance"] not in Provenance.ALL:
        raise ConnectorValidationError(
            f"Invalid provenance '{data['provenance']}'. Valid: {sorted(Provenance.ALL)}",
            field="provenance",
        )

    # confidence
    conf = data["confidence"]
    _validate_number(conf, "confidence")
    if conf < 0 or conf > 1:
        raise ConnectorValidationError(
            f"confidence must be 0.0-1.0, got: {conf}",
            field="confidence",
        )

    # review_status
    if data["review_status"] not in ReviewStatus.ALL:
        raise ConnectorValidationError(
            f"Invalid review_status '{data['review_status']}'. Valid: {sorted(ReviewStatus.ALL)}",
            field="review_status",
        )

    # compatibility_tags (optional)
    tags = data.get("compatibility_tags")
    if tags is not None:
        if not isinstance(tags, list):
            raise ConnectorValidationError(
                f"compatibility_tags must be array, got: {type(tags).__name__}",
                field="compatibility_tags",
            )
        for t in tags:
            if not isinstance(t, str):
                raise ConnectorValidationError(
                    f"compatibility_tags elements must be strings, got: {t}",
                    field="compatibility_tags",
                )
        if len(tags) != len(set(tags)):
            raise ConnectorValidationError(
                f"compatibility_tags must be unique, got: {tags}",
                field="compatibility_tags",
            )

    # profile (optional) — Schema: additionalProperties: false, 只有 width_m/height_m/depth_m
    profile = data.get("profile")
    if profile is not None:
        if not isinstance(profile, dict):
            raise ConnectorValidationError(
                f"profile must be object, got: {type(profile).__name__}",
                field="profile",
            )
        valid_profile_keys = {"width_m", "height_m", "depth_m"}
        for key in profile:
            if key not in valid_profile_keys:
                raise ConnectorValidationError(
                    f"Invalid profile key '{key}'. Valid: {sorted(valid_profile_keys)}",
                    field="profile",
                )
        for key in valid_profile_keys:
            if key in profile:
                val = profile[key]
                _validate_number(val, f"profile.{key}")
                # Schema: exclusiveMinimum 0 — MVP 严格遵循
                if val <= 0:
                    raise ConnectorValidationError(
                        f"profile.{key} must be > 0 (exclusiveMinimum: 0), got: {val}",
                        field=f"profile.{key}",
                    )

    # notes (optional)
    notes = data.get("notes", "")
    if notes and len(notes) > 1000:
        raise ConnectorValidationError(
            f"notes must be <= 1000 chars, got: {len(notes)}",
            field="notes",
        )


def validate_connectors_unique(connectors: List[Dict]) -> None:
    """
    验证 Connector ID 在列表内唯一。

    Raises:
        ConnectorValidationError: ID 重复
    """
    seen = set()
    for conn in connectors:
        cid = conn.get("connector_id", "")
        if cid in seen:
            raise ConnectorValidationError(
                f"Duplicate connector_id: '{cid}'",
                field="connector_id",
                connector_id=cid,
            )
        seen.add(cid)


# ============================================================================
# Connector Repository
# ============================================================================

class ConnectorRepository:
    """
    Connector CRUD 操作，基于 ManifestRepository。

    Connector 数据存储在 Manifest 的 connectors 数组中。
    所有操作通过 ManifestRepository.crud.update() 实现 Manifest JSON 持久化。
    """

    def __init__(self, manifest_repo: ManifestRepository):
        self.manifest_repo = manifest_repo

    def add_connector(self, asset_id: str, connector_data: Dict) -> Dict:
        """
        添加 Connector 到资产的 Manifest。

        验证 Connector 数据，检查 ID 唯一性，然后更新 Manifest。

        Returns:
            添加后的 Connector 数据字典

        Raises:
            ConnectorValidationError: 数据验证失败
            ConnectorDuplicateError: ID 重复
            ConnectorNotFoundError: 资产不存在（通过 ManifestRepository）
        """
        # 验证 Connector 数据
        validate_connector_data(connector_data)

        # 读取现有 Manifest
        record = self.manifest_repo.crud.read(asset_id)
        if record is None:
            raise ConnectorNotFoundError(asset_id, connector_data.get("connector_id", ""))

        # 确保 connectors 数组存在
        connectors = record.get("connectors", [])

        # 检查 ID 唯一性
        connector_id = connector_data["connector_id"]
        for existing in connectors:
            if existing.get("connector_id") == connector_id:
                raise ConnectorDuplicateError(asset_id, connector_id)

        # 添加新 Connector
        connectors.append(connector_data)

        # 更新 Manifest（通过 ManifestRepository，确保持久化+SQLite 同步）
        updated = self.manifest_repo.crud.update(asset_id, {"connectors": connectors})
        return connector_data

    def get_connectors(self, asset_id: str) -> List[Dict]:
        """
        获取资产的所有 Connector。

        Returns:
            Connector 数据字典列表，空列表表示无 Connector 或资产不存在
        """
        record = self.manifest_repo.crud.read(asset_id)
        if record is None:
            return []
        return record.get("connectors", [])

    def get_connector(self, asset_id: str, connector_id: str) -> Optional[Dict]:
        """
        获取单个 Connector。

        Returns:
            Connector 数据字典，None 表示不存在
        """
        connectors = self.get_connectors(asset_id)
        for conn in connectors:
            if conn.get("connector_id") == connector_id:
                return conn
        return None

    def update_connector(
        self, asset_id: str, connector_id: str, updates: Dict
    ) -> Dict:
        """
        更新 Connector 的指定字段。

        updates 中的字段会合并到现有 Connector 数据中。
        connector_id 不可更新。

        Returns:
            更新后的 Connector 数据字典

        Raises:
           !ConnectorNotFoundError: Connector 不存在
            ConnectorValidationError: 更新后数据验证失败
        """
        record = self.manifest_repo.crud.read(asset_id)
        if record is None:
            raise ConnectorNotFoundError(asset_id, connector_id)

        connectors = record.get("connectors", [])
        found_idx = None
        for i, conn in enumerate(connectors):
            if conn.get("connector_id") == connector_id:
                found_idx = i
                break

        if found_idx is None:
            raise ConnectorNotFoundError(asset_id, connector_id)

        # 合并更新（connector_id 不可更改）
        updated_data = dict(connectors[found_idx])
        for key, value in updates.items():
            if key == "connector_id":
                continue  # 不允许更改 ID
            updated_data[key] = value

        # 验证更新后的数据
        validate_connector_data(updated_data)

        # 如果 connector_id 被尝试更改，检查新 ID 不冲突
        new_id = updated_data["connector_id"]
        if new_id != connector_id:
            for i, conn in enumerate(connectors):
                if i != found_idx and conn.get("connector_id") == new_id:
                    raise ConnectorDuplicateError(asset_id, new_id)

        connectors[found_idx] = updated_data

        self.manifest_repo.crud.update(asset_id, {"connectors": connectors})
        return updated_data

    def delete_connector(self, asset_id: str, connector_id: str) -> bool:
        """
        删除 Connector。

        Returns:
            True 表示删除成功，False 表示 Connector 不存在

        Raises:
            ConnectorNotFoundError: 资产不存在
        """
        record = self.manifest_repo.crud.read(asset_id)
        if record is None:
            raise ConnectorNotFoundError(asset_id, connector_id)

        connectors = record.get("connectors", [])
        new_connectors = [
            conn for conn in connectors
            if conn.get("connector_id") != connector_id
        ]

        if len(new_connectors) == len(connectors):
            return False  # Connector 不存在

        self.manifest_repo.crud.update(asset_id, {"connectors": new_connectors})
        return True

    def load_external_json(self, json_path: str) -> List[Dict]:
        """
        从外部 Connector JSON 文件加载 Connector 列表。

        外部文件格式：{schema_version, asset_id, connectors[]}

        Returns:
            验证通过的 Connector 数据字典列表

        Raises:
            ConnectorValidationError: 文件格式或 Connector 数据验证失败
            FileNotFoundError: 文件不存在
            json.JSONDecodeError: JSON 解析失败
        """
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        # 验证外部文件格式
        if not isinstance(data, dict):
            raise ConnectorValidationError(
                f"External JSON must be object, got: {type(data).__name__}"
            )

        # 拒绝未知顶层字段（与 connector_external_v1.json additionalProperties:false 一致）
        allowed_top_keys = {"schema_version", "asset_id", "connectors"}
        unknown_top = set(data.keys()) - allowed_top_keys
        if unknown_top:
            raise ConnectorValidationError(
                f"Unknown top-level fields in external JSON: "
                f"{sorted(unknown_top)}. Allowed: {sorted(allowed_top_keys)}",
                field=sorted(unknown_top)[0],
            )

        # required 顶层字段
        required_keys = {"schema_version", "asset_id", "connectors"}
        for key in required_keys:
            if key not in data:
                raise ConnectorValidationError(
                    f"External JSON missing required key: {key}", field=key
                )

        # schema_version
        if data["schema_version"] != "1.0":
            raise ConnectorValidationError(
                f"Unsupported schema_version: {data['schema_version']}. Expected: 1.0",
                field="schema_version",
            )

        # asset_id — 类型和非空验证
        asset_id = data["asset_id"]
        if not isinstance(asset_id, str) or len(asset_id) < 1:
            raise ConnectorValidationError(
                f"asset_id must be non-empty string, got: '{asset_id}'",
                field="asset_id",
            )

        # connectors — 必须是数组
        connectors = data["connectors"]
        if not isinstance(connectors, list):
            raise ConnectorValidationError(
                f"connectors must be array, got: {type(connectors).__name__}",
                field="connectors",
            )

        # 拒绝非对象 Connector 数组元素
        for i, conn in enumerate(connectors):
            if not isinstance(conn, dict):
                raise ConnectorValidationError(
                    f"connectors[{i}] must be object, got: {type(conn).__name__}",
                    field=f"connectors[{i}]",
                )

        # 验证每个 Connector
        for conn in connectors:
            validate_connector_data(conn)

        # 验证 ID 唯一性
        validate_connectors_unique(connectors)

        return connectors

    def import_external_json(self, json_path: str) -> List[Dict]:
        """
        从外部 Connector JSON 文件导入 Connector 到对应资产的 Manifest。

        读取外部文件，验证数据，然后将 Connector 添加到 Manifest 中。
        如果资产已有同 ID 的 Connector，抛出 ConnectorDuplicateError。

        Returns:
            导入的 Connector 数据字典列表

        Raises:
            ConnectorValidationError: 数据验证失败
            ConnectorDuplicateError: ID 重复
            ConnectorNotFoundError: 外部文件中的 asset_id 对应的资产不存在
        """
        connectors = self.load_external_json(json_path)

        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        asset_id = data["asset_id"]

        # 验证资产存在
        record = self.manifest_repo.crud.read(asset_id)
        if record is None:
            raise ConnectorNotFoundError(asset_id, "(external file)")

        # 逐个添加（检查与现有 Connector 的 ID 冲突）
        existing_connectors = record.get("connectors", [])
        existing_ids = {
            conn.get("connector_id") for conn in existing_connectors
        }

        # 检查外部文件内部 ID 唯一性（load_external_json 已验证）
        # 检查与现有 Manifest 中 Connector 的 ID 冲突
        for conn in connectors:
            if conn["connector_id"] in existing_ids:
                raise ConnectorDuplicateError(asset_id, conn["connector_id"])

        # 批量添加
        all_connectors = existing_connectors + connectors
        self.manifest_repo.crud.update(asset_id, {"connectors": all_connectors})

        return connectors
