"""
Phase 4 — Connector Service 统一入口

为 Phase 5 Recipe/Composer 提供稳定的 Connector 服务接口。
封装检测、兼容性、匹配、验证四个子模块，提供基于 asset_id 的高层 API。

API 列表（对应 PHASE4_MODULAR_CONNECTORS_PLAN.md L.1）：
1. get_connectors(asset_id) — 获取资产的所有 Connector
2. get_approved_connectors(asset_id) — 获取已批准的 Connector
3. match_connectors(source_asset_id, target_asset_id, source_world_transform) — 匹配两个资产的 Connector
4. validate_connection(...) — 验证连接结果
5. detect_connectors(asset_id, mode) — 检测/生成 Connector
"""

import math
from typing import Dict, List, Optional

from .models import ConnectorType, Provenance, ReviewStatus
from .repository import ConnectorRepository, validate_connector_data
from .detection.geometric import infer_connectors
from .detection.explicit import detect_connectors_from_manifest
from .compatibility.engine import check_compatibility
from .matching.engine import match_connectors as _match_connectors
from .matching.transform_solver import solve_placement_transform
from .validation.engine import validate_connection as _validate_connection
from .validation.engine import validate_connections as _validate_connections
from .math_utils import (
    mat3_from_euler_deg,
    mat4_from_rotation_basis,
    mat4_from_translation,
    mat4_identity,
    mat4_mul,
)


class ConnectorService:
    """
    统一 Connector 服务入口。

    封装检测、兼容性、匹配、验证四个子模块，
    提供基于 asset_id 的高层 API，供 Phase 5 Recipe/Composer 调用。

    Args:
        manifest_repo: ManifestRepository 实例，用于资产数据读写
    """

    def __init__(self, manifest_repo):
        self.manifest_repo = manifest_repo
        self.connector_repo = ConnectorRepository(manifest_repo)

    # ========================================================================
    # 1. 获取 Connector
    # ========================================================================

    def get_connectors(self, asset_id: str) -> List[Dict]:
        """
        获取资产的所有 Connector。

        Args:
            asset_id: 资产 ID

        Returns:
            Connector 数据字典列表，空列表表示无 Connector 或资产不存在
        """
        return self.connector_repo.get_connectors(asset_id)

    def get_approved_connectors(self, asset_id: str) -> List[Dict]:
        """
        获取已批准（review_status == "approved"）的 Connector。

        Args:
            asset_id: 资产 ID

        Returns:
            已批准的 Connector 数据字典列表
        """
        connectors = self.get_connectors(asset_id)
        return [
            c for c in connectors
            if c.get("review_status") == ReviewStatus.APPROVED
        ]

    def get_connector(self, asset_id: str, connector_id: str) -> Optional[Dict]:
        """
        获取单个 Connector。

        Args:
            asset_id: 资产 ID
            connector_id: Connector ID

        Returns:
            Connector 数据字典，None 表示未找到
        """
        return self.connector_repo.get_connector(asset_id, connector_id)

    # ========================================================================
    # 2. 检测/生成 Connector
    # ========================================================================

    def detect_connectors(
        self,
        asset_id: str,
        mode: str = "hybrid",
    ) -> List[Dict]:
        """
        检测/生成资产的 Connector。

        Args:
            asset_id: 资产 ID
            mode: 检测模式
                - "explicit": 仅从命名节点检测
                - "geometric": 仅从几何推断
                - "hybrid": 先显式检测，再几何推断，合并结果（默认）

        Returns:
            检测到的 Connector 数据字典列表

        检测结果会保存到资产的 Manifest 中。
        hybrid 模式下，显式检测的 Connector 优先（如有相同 connector_id 则保留显式结果）。
        """
        record = self.manifest_repo.crud.read(asset_id)
        if record is None:
            return []

        detected: List[Dict] = []
        explicit_connectors: List[Dict] = []
        geometric_connectors: List[Dict] = []

        if mode in ("explicit", "hybrid"):
            explicit_connectors = detect_connectors_from_manifest(record)

        if mode in ("geometric", "hybrid"):
            geometric_connectors = infer_connectors(record)

        if mode == "explicit":
            detected = explicit_connectors
        elif mode == "geometric":
            detected = geometric_connectors
        elif mode == "hybrid":
            # 合并：显式检测优先，几何推断补充
            seen_ids = set()
            for c in explicit_connectors:
                detected.append(c)
                seen_ids.add(c["connector_id"])
            for c in geometric_connectors:
                if c["connector_id"] not in seen_ids:
                    detected.append(c)
        else:
            raise ValueError(f"Invalid mode: '{mode}'. Valid: explicit, geometric, hybrid")

        # 验证每个 Connector 数据
        valid_connectors = []
        for c in detected:
            try:
                validate_connector_data(c)
                valid_connectors.append(c)
            except Exception:
                continue

        # 保存到 Manifest
        # 检测结果不为空：合并新检测的 Connector 与旧的人工标注 Connector
        #   （provenance=manual），manual Connector 的 connector_id 不与检测结果冲突时保留
        # 检测结果为空：保留人工标注（provenance=manual）的旧 Connector，
        #   清除非人工标注的旧数据，避免旧检测结果残留导致不一致
        old_connectors = record.get("connectors", [])
        manual_connectors = [
            c for c in old_connectors
            if c.get("provenance") == Provenance.MANUAL
        ]
        if valid_connectors:
            seen_ids = {c["connector_id"] for c in valid_connectors}
            for mc in manual_connectors:
                if mc["connector_id"] not in seen_ids:
                    valid_connectors.append(mc)
            self.manifest_repo.crud.update(asset_id, {"connectors": valid_connectors})
        else:
            self.manifest_repo.crud.update(asset_id, {"connectors": manual_connectors})

        return valid_connectors

    # ========================================================================
    # 3. 匹配 Connector
    # ========================================================================

    def match_connectors(
        self,
        source_asset_id: str,
        target_asset_id: str,
        source_world_transform: List[List[float]],
        angle_tolerance_deg: float = 2.0,
        size_tolerance: float = 0.05,
    ) -> Dict:
        """
        匹配两个资产的 Connector，返回候选匹配列表。

        Args:
            source_asset_id: 源资产 ID（已放置的资产）
            target_asset_id: 目标资产 ID（待放置的资产）
            source_world_transform: 源资产的 4×4 世界变换矩阵
            angle_tolerance_deg: 方向角度容差
            size_tolerance: 尺寸容差

        Returns:
            {
                "matches": [...],  # 兼容且求解成功的匹配
                "rejected": [...],  # 不兼容或求解失败的
            }

        匹配列表按 (match_score desc, source_connector_id asc, target_connector_id asc) 排序。
        """
        source_connectors = self.get_connectors(source_asset_id)
        target_connectors = self.get_connectors(target_asset_id)

        if not source_connectors or not target_connectors:
            return {"matches": [], "rejected": []}

        return _match_connectors(
            source_connectors,
            target_connectors,
            source_world_transform,
            angle_tolerance_deg,
            size_tolerance,
        )

    # ========================================================================
    # 4. 验证连接
    # ========================================================================

    def validate_connection(
        self,
        source_asset_id: str,
        target_asset_id: str,
        source_connector_id: str,
        target_connector_id: str,
        source_world_transform: List[List[float]],
        target_world_transform: List[List[float]],
        position_tolerance: float = 0.02,
        angle_tolerance_deg: float = 2.0,
        size_tolerance: float = 0.05,
    ):
        """
        验证单个连接对是否满足所有约束。

        Args:
            source_asset_id: 源资产 ID
            target_asset_id: 目标资产 ID
            source_connector_id: 源 Connector ID
            target_connector_id: 目标 Connector ID
            source_world_transform: 源资产的 4×4 世界变换矩阵
            target_world_transform: 目标资产的 4×4 世界变换矩阵
            position_tolerance: 位置容差（米）
            angle_tolerance_deg: 角度容差（度）
            size_tolerance: 尺寸容差（米）

        Returns:
            ValidationResult
        """
        source_conn = self.get_connector(source_asset_id, source_connector_id)
        target_conn = self.get_connector(target_asset_id, target_connector_id)

        if source_conn is None:
            raise ValueError(
                f"Connector '{source_connector_id}' not found in asset '{source_asset_id}'"
            )
        if target_conn is None:
            raise ValueError(
                f"Connector '{target_connector_id}' not found in asset '{target_asset_id}'"
            )

        return _validate_connection(
            source_conn, target_conn,
            source_world_transform, target_world_transform,
            position_tolerance, angle_tolerance_deg, size_tolerance,
        )

    # ========================================================================
    # 5. 端到端：连接两个资产
    # ========================================================================

    def connect_assets(
        self,
        source_asset_id: str,
        target_asset_id: str,
        source_world_transform: List[List[float]],
        source_connector_id: str = "",
        target_connector_id: str = "",
        angle_tolerance_deg: float = 2.0,
        size_tolerance: float = 0.05,
        position_tolerance: float = 0.02,
    ) -> Dict:
        """
        端到端连接两个资产：匹配 → 求解 Transform → 验证。

        如果不指定 connector_id，则自动选择最高分的匹配。

        Args:
            source_asset_id: 源资产 ID
            target_asset_id: 目标资产 ID
            source_world_transform: 源资产的 4×4 世界变换矩阵
            source_connector_id: 指定源 Connector（空字符串表示自动选择）
            target_connector_id: 指定目标 Connector（空字符串表示自动选择）
            angle_tolerance_deg: 方向角度容差
            size_tolerance: 尺寸容差
            position_tolerance: 位置容差

        Returns:
            {
                "success": bool,
                "match": {...} or None,  # 选中的匹配
                "validation": {...} or None,  # 验证结果
                "placement_transform": {...} or None,  # 目标资产的放置 Transform
                "error": str,  # 失败原因
            }
        """
        # Step 1: 匹配
        match_result = self.match_connectors(
            source_asset_id, target_asset_id,
            source_world_transform,
            angle_tolerance_deg, size_tolerance,
        )

        if not match_result["matches"]:
            return {
                "success": False,
                "match": None,
                "validation": None,
                "placement_transform": None,
                "error": "no compatible matches found",
            }

        # Step 2: 选择匹配
        selected_match = None
        if source_connector_id and target_connector_id:
            # 同时指定：必须匹配指定组合
            for m in match_result["matches"]:
                if (m["source_connector_id"] == source_connector_id
                        and m["target_connector_id"] == target_connector_id):
                    selected_match = m
                    break
            if selected_match is None:
                return {
                    "success": False,
                    "match": None,
                    "validation": None,
                    "placement_transform": None,
                    "error": (
                        f"specified match ({source_connector_id}, "
                        f"{target_connector_id}) not found"
                    ),
                }
        elif source_connector_id:
            # 只指定 source：筛选该源 Connector 的匹配，选最高分
            candidates = [
                m for m in match_result["matches"]
                if m["source_connector_id"] == source_connector_id
            ]
            if not candidates:
                return {
                    "success": False,
                    "match": None,
                    "validation": None,
                    "placement_transform": None,
                    "error": (
                        f"no matches for source connector "
                        f"'{source_connector_id}'"
                    ),
                }
            selected_match = candidates[0]
        elif target_connector_id:
            # 只指定 target：筛选该目标 Connector 的匹配，选最高分
            candidates = [
                m for m in match_result["matches"]
                if m["target_connector_id"] == target_connector_id
            ]
            if not candidates:
                return {
                    "success": False,
                    "match": None,
                    "validation": None,
                    "placement_transform": None,
                    "error": (
                        f"no matches for target connector "
                        f"'{target_connector_id}'"
                    ),
                }
            selected_match = candidates[0]
        else:
            # 两者均未指定：自动选择最高分匹配
            selected_match = match_result["matches"][0]

        # Step 3: 提取 Placement Transform
        transform = selected_match.get("recommended_transform")
        if not transform or not transform.get("success"):
            return {
                "success": False,
                "match": selected_match,
                "validation": None,
                "placement_transform": None,
                "error": "transform solve failed",
            }

        # Step 4: 构建 target 世界变换矩阵
        pos_b = transform["position_m"]
        rot_b = transform["rotation_deg"]
        target_world_transform = mat4_mul(
            mat4_from_translation(*pos_b),
            mat4_from_rotation_basis(mat3_from_euler_deg(*rot_b)),
        )

        # Step 5: 验证
        source_conn = self.get_connector(
            source_asset_id, selected_match["source_connector_id"]
        )
        target_conn = self.get_connector(
            target_asset_id, selected_match["target_connector_id"]
        )

        validation = _validate_connection(
            source_conn, target_conn,
            source_world_transform, target_world_transform,
            position_tolerance, angle_tolerance_deg, size_tolerance,
        )

        return {
            "success": validation.valid,
            "match": selected_match,
            "validation": validation.to_dict(),
            "placement_transform": {
                "position_m": pos_b,
                "rotation_deg": rot_b,
                "scale": [1.0, 1.0, 1.0],
            },
            "error": "" if validation.valid else "; ".join(
                e["message"] for e in validation.to_dict()["errors"]
            ),
        }
