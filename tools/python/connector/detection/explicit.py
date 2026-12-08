"""
Phase 4 Task 2 — 显式连接点检测

从 GeometryAnalyzer 提取的 nodes 数据中检测显式连接点：
1. 命名节点：节点名以 `connector_` 或 `conn_` 开头
2. 外部 JSON 文件：通过 ConnectorRepository.load_external_json() 读取（已在 Task 1 实现）

命名节点检测规则：
- 节点名格式：`connector_<id>` 或 `conn_<id>`，其中 `<id>` 作为 connector_id
- 节点的 transform（position + rotation_deg）直接作为 Connector 的 local_position 和 local_rotation_deg
- 节点类型（MESH/EMPTY）不影响检测，EMPTY 常用作连接标记
- 检测结果的 provenance = "manual"（显式标注），confidence = 1.0，review_status = "approved"
  （命名节点是资产作者显式标注的，可信度最高）

坐标系约定：
- nodes 中的 transform 使用 Asset local 坐标系（分析坐标系 +Z up）
- Connector local_position 和 local_rotation_deg 也使用 Asset local 坐标系
- 因此命名节点的 transform 可以直接作为 Connector 数据，无需坐标转换
"""

import re
from typing import Dict, List, Optional

from connector.models import ConnectorType, Provenance, ReviewStatus


# ============================================================================
# 命名节点检测
# ============================================================================

# 匹配 connector_ 或 conn_ 前缀的节点名
_CONNECTOR_NAME_PATTERN = re.compile(r'^(?:connector_|conn_)(.+)$')


def detect_connectors_from_nodes(nodes: List[Dict]) -> List[Dict]:
    """
    从 GeometryAnalyzer 提取的 nodes 列表中检测显式连接点。

    扫描节点名，查找以 `connector_` 或 `conn_` 开头的节点，
    将其 transform 转换为 Connector 数据。

    Args:
        nodes: GeometryAnalyzer 分析结果中的 nodes 列表，
               每个节点包含 node_path, node_type, transform 等字段

    Returns:
        检测到的 Connector 数据字典列表。空列表表示未检测到显式连接点。
        每个 Connector 字典可通过 validate_connector_data() 验证。

    命名节点格式：
        connector_left_edge → connector_id = "left_edge"
        conn_right_edge     → connector_id = "right_edge"

    检测结果的 provenance = "manual"，confidence = 1.0，review_status = "approved"
    （命名节点是资产作者显式标注的连接点，可信度最高）
    """
    if not isinstance(nodes, list):
        return []

    connectors = []
    seen_ids = set()

    for node in nodes:
        if not isinstance(node, dict):
            continue

        node_path = node.get("node_path", "")
        if not isinstance(node_path, str) or not node_path:
            continue

        # 从 node_path 中提取节点名（最后一段）
        # node_path 格式: "Parent/Child/connector_left_edge"
        node_name = node_path.split("/")[-1]

        match = _CONNECTOR_NAME_PATTERN.match(node_name)
        if not match:
            continue

        connector_id = match.group(1)
        if not connector_id or connector_id in seen_ids:
            continue

        # 提取 transform
        transform = node.get("transform")
        if not isinstance(transform, dict):
            continue

        position = transform.get("position")
        rotation_deg = transform.get("rotation_deg")
        if not isinstance(position, list) or len(position) != 3:
            continue
        if not isinstance(rotation_deg, list) or len(rotation_deg) != 3:
            continue

        # 验证数值合法性（拒绝 bool/NaN/Infinity）
        has_invalid = False
        for v in position + rotation_deg:
            if isinstance(v, bool):
                has_invalid = True
                break
            if not isinstance(v, (int, float)):
                has_invalid = True
                break
            import math
            if isinstance(v, float) and not math.isfinite(v):
                has_invalid = True
                break
        if has_invalid:
            continue

        # 创建 Connector 数据
        connector_data = {
            "connector_id": connector_id,
            "type": ConnectorType.GENERIC_ATTACH,  # 命名节点默认为通用附着点
            "local_position": list(position),
            "local_rotation_deg": list(rotation_deg),
            "provenance": Provenance.MANUAL,
            "confidence": 1.0,
            "review_status": ReviewStatus.APPROVED,
        }

        seen_ids.add(connector_id)
        connectors.append(connector_data)

    return connectors


def detect_connectors_from_manifest(manifest_record: Dict) -> List[Dict]:
    """
    从 Manifest 记录中检测显式连接点（命名节点）。

    从 Manifest 的 analysis.nodes 字段中查找命名节点。

    Args:
        manifest_record: Manifest 记录字典

    Returns:
        检测到的 Connector 数据字典列表
    """
    analysis = manifest_record.get("analysis")
    if not isinstance(analysis, dict):
        return []
    nodes = analysis.get("nodes")
    return detect_connectors_from_nodes(nodes)
