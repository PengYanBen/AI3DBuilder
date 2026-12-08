"""
Phase 4 Task 2 — 显式连接点检测测试

测试 detect_connectors_from_nodes() 和 detect_connectors_from_manifest()，
验证命名节点检测、数据提取、边界情况处理。
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from connector.detection.explicit import (
    detect_connectors_from_nodes,
    detect_connectors_from_manifest,
)
from connector.models import ConnectorType, Provenance, ReviewStatus


def make_node(
    node_path="connector_test",
    node_type="EMPTY",
    position=None,
    rotation_deg=None,
):
    return {
        "node_path": node_path,
        "node_type": node_type,
        "transform": {
            "position": position or [0, 0, 0],
            "rotation_deg": rotation_deg or [0, 0, 0],
        },
    }


# ============================================================================
# detect_connectors_from_nodes 测试
# ============================================================================

class TestDetectFromNodes(unittest.TestCase):

    def test_connector_prefix(self):
        """connector_ 前缀的节点被检测"""
        nodes = [make_node(node_path="connector_left_edge")]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["connector_id"], "left_edge")

    def test_conn_prefix(self):
        """conn_ 前缀的节点被检测"""
        nodes = [make_node(node_path="conn_right_edge")]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["connector_id"], "right_edge")

    def test_no_matching_nodes(self):
        """没有命名节点时返回空列表"""
        nodes = [
            make_node(node_path="Cube"),
            make_node(node_path="Wall"),
        ]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result, [])

    def test_multiple_connectors(self):
        """多个命名节点都被检测"""
        nodes = [
            make_node(node_path="connector_left"),
            make_node(node_path="connector_right"),
            make_node(node_path="conn_top"),
        ]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(len(result), 3)
        ids = {c["connector_id"] for c in result}
        self.assertEqual(ids, {"left", "right", "top"})

    def test_nested_node_path(self):
        """嵌套路径中的节点名被正确提取"""
        nodes = [make_node(node_path="Parent/Child/connector_bottom")]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["connector_id"], "bottom")

    def test_duplicate_connector_id(self):
        """重复的 connector_id 只保留第一个"""
        nodes = [
            make_node(node_path="connector_edge", position=[1, 0, 0]),
            make_node(node_path="connector_edge", position=[2, 0, 0]),
        ]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["local_position"], [1, 0, 0])

    def test_empty_nodes(self):
        """空 nodes 列表"""
        result = detect_connectors_from_nodes([])
        self.assertEqual(result, [])

    def test_none_nodes(self):
        """None 输入"""
        result = detect_connectors_from_nodes(None)
        self.assertEqual(result, [])

    def test_non_list_nodes(self):
        """非列表输入"""
        result = detect_connectors_from_nodes("not a list")
        self.assertEqual(result, [])

    def test_non_dict_node(self):
        """列表中的非字典元素被跳过"""
        nodes = ["not a dict", 42, make_node(node_path="connector_valid")]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["connector_id"], "valid")

    def test_empty_node_path(self):
        """空 node_path 被跳过"""
        nodes = [make_node(node_path="")]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result, [])

    def test_non_string_node_path(self):
        """非字符串 node_path 被跳过"""
        nodes = [{"node_path": 123, "transform": {}}]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result, [])

    def test_missing_transform(self):
        """缺少 transform 的节点被跳过"""
        nodes = [{"node_path": "connector_no_transform"}]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result, [])

    def test_transform_not_dict(self):
        """transform 不是字典时跳过"""
        nodes = [{"node_path": "connector_bad_transform", "transform": "bad"}]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result, [])

    def test_missing_position(self):
        """transform 中缺少 position 被跳过"""
        nodes = [{
            "node_path": "connector_no_pos",
            "transform": {"rotation_deg": [0, 0, 0]},
        }]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result, [])

    def test_missing_rotation(self):
        """transform 中缺少 rotation_deg 被跳过"""
        nodes = [{
            "node_path": "connector_no_rot",
            "transform": {"position": [0, 0, 0]},
        }]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result, [])

    def test_invalid_position_length(self):
        """position 不是 3 元素列表被跳过"""
        nodes = [{
            "node_path": "connector_bad_pos",
            "transform": {"position": [0, 0], "rotation_deg": [0, 0, 0]},
        }]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result, [])

    def test_invalid_rotation_length(self):
        """rotation_deg 不是 3 元素列表被跳过"""
        nodes = [{
            "node_path": "connector_bad_rot",
            "transform": {"position": [0, 0, 0], "rotation_deg": [0, 0]},
        }]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result, [])

    def test_position_and_rotation_extracted(self):
        """position 和 rotation_deg 被正确提取"""
        nodes = [make_node(
            node_path="connector_test",
            position=[1.5, 2.0, 3.5],
            rotation_deg=[10, 20, 30],
        )]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["local_position"], [1.5, 2.0, 3.5])
        self.assertEqual(result[0]["local_rotation_deg"], [10, 20, 30])

    def test_default_type_is_generic_attach(self):
        """命名节点默认类型为 generic_attach"""
        nodes = [make_node(node_path="connector_test")]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result[0]["type"], ConnectorType.GENERIC_ATTACH)

    def test_provenance_is_manual(self):
        """命名节点 provenance = manual"""
        nodes = [make_node(node_path="connector_test")]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result[0]["provenance"], Provenance.MANUAL)

    def test_confidence_is_1(self):
        """命名节点 confidence = 1.0"""
        nodes = [make_node(node_path="connector_test")]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result[0]["confidence"], 1.0)

    def test_review_status_is_approved(self):
        """命名节点 review_status = approved"""
        nodes = [make_node(node_path="connector_test")]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result[0]["review_status"], ReviewStatus.APPROVED)

    def test_mesh_node_type(self):
        """MESH 类型节点也可以作为连接点"""
        nodes = [make_node(node_path="connector_mesh", node_type="MESH")]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["connector_id"], "mesh")

    def test_empty_node_type(self):
        """EMPTY 类型节点常作为连接标记"""
        nodes = [make_node(node_path="connector_empty", node_type="EMPTY")]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(len(result), 1)

    def test_nan_position_skipped(self):
        """NaN 值的 position 被跳过"""
        nodes = [{
            "node_path": "connector_nan",
            "transform": {
                "position": [float("nan"), 0, 0],
                "rotation_deg": [0, 0, 0],
            },
        }]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result, [])

    def test_inf_position_skipped(self):
        """Infinity 值的 position 被跳过"""
        nodes = [{
            "node_path": "connector_inf",
            "transform": {
                "position": [float("inf"), 0, 0],
                "rotation_deg": [0, 0, 0],
            },
        }]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result, [])

    def test_mixed_valid_invalid_nodes(self):
        """混合有效和无效节点"""
        nodes = [
            make_node(node_path="connector_valid", position=[1, 2, 3]),
            {"node_path": "connector_no_transform"},
            make_node(node_path="Cube"),  # 不匹配前缀
            make_node(node_path="conn_also_valid", position=[4, 5, 6]),
        ]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(len(result), 2)
        ids = {c["connector_id"] for c in result}
        self.assertEqual(ids, {"valid", "also_valid"})

    def test_connector_underscore_only(self):
        """connector_ 后面没有 id 的节点被跳过"""
        nodes = [make_node(node_path="connector_")]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result, [])

    def test_conn_underscore_only(self):
        """conn_ 后面没有 id 的节点被跳过"""
        nodes = [make_node(node_path="conn_")]
        result = detect_connectors_from_nodes(nodes)
        self.assertEqual(result, [])


# ============================================================================
# detect_connectors_from_manifest 测试
# ============================================================================

class TestDetectFromManifest(unittest.TestCase):

    def test_valid_manifest(self):
        """从 Manifest 的 analysis.nodes 中检测连接点"""
        manifest = {
            "analysis": {
                "nodes": [
                    make_node(node_path="connector_left"),
                    make_node(node_path="conn_right"),
                ],
            },
        }
        result = detect_connectors_from_manifest(manifest)
        self.assertEqual(len(result), 2)

    def test_no_analysis(self):
        """Manifest 没有 analysis 字段"""
        result = detect_connectors_from_manifest({})
        self.assertEqual(result, [])

    def test_analysis_not_dict(self):
        """analysis 不是字典"""
        result = detect_connectors_from_manifest({"analysis": "bad"})
        self.assertEqual(result, [])

    def test_no_nodes(self):
        """Manifest analysis 没有 nodes 字段"""
        result = detect_connectors_from_manifest({"analysis": {}})
        self.assertEqual(result, [])

    def test_nodes_empty(self):
        """Manifest analysis.nodes 为空列表"""
        result = detect_connectors_from_manifest({"analysis": {"nodes": []}})
        self.assertEqual(result, [])

    def test_nodes_none(self):
        """Manifest analysis.nodes 为 None"""
        result = detect_connectors_from_manifest({"analysis": {"nodes": None}})
        self.assertEqual(result, [])

    def test_no_matching_nodes_in_manifest(self):
        """Manifest 中没有命名节点"""
        manifest = {
            "analysis": {
                "nodes": [
                    make_node(node_path="Cube"),
                    make_node(node_path="Wall"),
                ],
            },
        }
        result = detect_connectors_from_manifest(manifest)
        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()
