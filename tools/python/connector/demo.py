"""
Phase 4 — 最小集成演示

演示完整的 Connector 流程：检测 → 兼容 → 匹配 → 验证
使用合成墙体数据，无需 Blender 或真实 GLB 文件。

运行方式：
    python tools/python/connector/demo.py
"""

import os
import sys

# 添加 tools/python 到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from connector.detection.geometric import infer_connectors
from connector.detection.explicit import detect_connectors_from_nodes
from connector.compatibility.engine import check_compatibility
from connector.matching.engine import match_connectors
from connector.validation.engine import validate_connection
from connector.math_utils import (
    mat4_identity,
    mat4_from_translation,
    mat4_from_rotation_basis,
    mat3_from_euler_deg,
    mat4_mul,
)


def make_wall_manifest(name="wall"):
    """创建 4m × 0.25m × 3m 墙体的合成 Manifest"""
    return {
        "asset_id": f"demo_{name}",
        "analysis": {
            "bounds": {
                "min": [-2.0, -0.125, 0.0],
                "max": [2.0, 0.125, 3.0],
                "dimensions": [4.0, 0.25, 3.0],
                "reference": "asset_local",
            },
        },
        "classification": {
            "category": "architecture",
            "subcategory": "wall",
            "confidence": 1.0,
            "provenance": "rules",
            "needs_review": False,
        },
    }


def make_explicit_wall_nodes():
    """创建显式标注的连接点节点数据"""
    return [
        {
            "node_path": "connector_left_edge",
            "node_type": "EMPTY",
            "transform": {
                "position": [-2, 0, 1.5],
                "rotation_deg": [0, 90, 0],
            },
        },
        {
            "node_path": "connector_right_edge",
            "node_type": "EMPTY",
            "transform": {
                "position": [2, 0, 1.5],
                "rotation_deg": [0, -90, 0],
            },
        },
    ]


def print_section(title):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


def print_connectors(connectors, label=""):
    for c in connectors:
        print(f"  {label}{c['connector_id']}: type={c['type']}, "
              f"pos={c['local_position']}, rot={c['local_rotation_deg']}, "
              f"prov={c.get('provenance', '?')}")


def demo_geometric_inference():
    """演示 1: 几何推断检测 Connector"""
    print_section("演示 1: 几何推断检测 Connector")

    wall = make_wall_manifest("wall_a")
    connectors = infer_connectors(wall)

    print(f"\n  墙体尺寸: 4m × 0.25m × 3m")
    print(f"  推断出 {len(connectors)} 个 Connector:")
    print_connectors(connectors)

    return connectors


def demo_explicit_detection():
    """演示 2: 显式检测（命名节点）"""
    print_section("演示 2: 显式检测（命名节点）")

    nodes = make_explicit_wall_nodes()
    connectors = detect_connectors_from_nodes(nodes)

    print(f"\n  输入 {len(nodes)} 个命名节点:")
    for n in nodes:
        print(f"    {n['node_path']} ({n['node_type']})")

    print(f"\n  检测出 {len(connectors)} 个 Connector:")
    print_connectors(connectors)

    return connectors


def demo_compatibility_check():
    """演示 3: 兼容性判断"""
    print_section("演示 3: 兼容性判断")

    wall_a = make_wall_manifest("wall_a")
    wall_b = make_wall_manifest("wall_b")
    connectors_a = infer_connectors(wall_a)
    connectors_b = infer_connectors(wall_b)

    left = next(c for c in connectors_a if c["connector_id"] == "left_edge")
    right = next(c for c in connectors_b if c["connector_id"] == "right_edge")

    print(f"\n  Wall A left_edge: rot={left['local_rotation_deg']}")
    print(f"  Wall B right_edge: rot={right['local_rotation_deg']}")

    result = check_compatibility(left, right)
    print(f"\n  兼容性: {'✓ 兼容' if result.compatible else '✗ 不兼容'}")
    print(f"  原因: {result.reason}")
    for check_name, (passed, detail) in result.checks.items():
        status = "✓" if passed else "✗"
        print(f"    {status} {check_name}: {detail}")

    return left, right


def demo_matching():
    """演示 4: 匹配引擎"""
    print_section("演示 4: 匹配引擎")

    wall_a = make_wall_manifest("wall_a")
    wall_b = make_wall_manifest("wall_b")
    connectors_a = infer_connectors(wall_a)
    connectors_b = infer_connectors(wall_b)

    result = match_connectors(connectors_a, connectors_b, mat4_identity())

    print(f"\n  Wall A: {len(connectors_a)} 个 Connector")
    print(f"  Wall B: {len(connectors_b)} 个 Connector")
    print(f"\n  匹配结果: {len(result['matches'])} 个匹配, {len(result['rejected'])} 个拒绝")

    for m in result["matches"]:
        print(f"\n  ✓ 匹配: {m['source_connector_id']} → {m['target_connector_id']}")
        print(f"    评分: {m['match_score']:.4f}")
        print(f"    Transform: pos={m['recommended_transform']['position_m']}, "
              f"rot={m['recommended_transform']['rotation_deg']}")
        print(f"    原因: {m['match_reasons']}")

    for r in result["rejected"][:3]:
        print(f"\n  ✗ 拒绝: {r['source_connector_id']} → {r['target_connector_id']}")
        print(f"    原因: {r['reject_reason']}")

    return result


def demo_validation():
    """演示 5: 验证引擎"""
    print_section("演示 5: 验证引擎")

    wall_a = make_wall_manifest("wall_a")
    wall_b = make_wall_manifest("wall_b")
    connectors_a = infer_connectors(wall_a)
    connectors_b = infer_connectors(wall_b)

    result = match_connectors(connectors_a, connectors_b, mat4_identity())
    if not result["matches"]:
        print("  无匹配结果")
        return

    match = result["matches"][0]
    transform = match["recommended_transform"]

    # 构建 target 世界变换
    pos_b = transform["position_m"]
    rot_b = transform["rotation_deg"]
    target_wt = mat4_mul(
        mat4_from_translation(*pos_b),
        mat4_from_rotation_basis(mat3_from_euler_deg(*rot_b)),
    )

    source_conn = next(
        c for c in connectors_a
        if c["connector_id"] == match["source_connector_id"]
    )
    target_conn = next(
        c for c in connectors_b
        if c["connector_id"] == match["target_connector_id"]
    )

    validation = validate_connection(
        source_conn, target_conn, mat4_identity(), target_wt
    )

    print(f"\n  连接: {match['source_connector_id']} → {match['target_connector_id']}")
    print(f"  Placement: pos={pos_b}, rot={rot_b}")
    print(f"\n  验证结果: {'✓ 通过' if validation.valid else '✗ 失败'}")

    if validation.errors:
        for e in validation.errors:
            print(f"    ✗ ERROR [{e.code}]: {e.message}")
    if validation.warnings:
        for w in validation.warnings:
            print(f"    ⚠ WARNING [{w.code}]: {w.message}")

    print(f"\n  Diagnostics:")
    for k, v in validation.diagnostics.items():
        print(f"    {k}: {v}")


def demo_full_pipeline():
    """演示 6: 完整端到端流程"""
    print_section("演示 6: 完整端到端流程")

    print("\n  场景: 两堵相同尺寸的墙体首尾连接")
    print("  Wall A 放在原点，Wall B 连接到 Wall A 的左侧")

    # Step 1: 检测
    wall_a = make_wall_manifest("wall_a")
    wall_b = make_wall_manifest("wall_b")
    conn_a = infer_connectors(wall_a)
    conn_b = infer_connectors(wall_b)
    print(f"\n  Step 1 检测: Wall A {len(conn_a)} 个, Wall B {len(conn_b)} 个 Connector")

    # Step 2: 匹配
    result = match_connectors(conn_a, conn_b, mat4_identity())
    print(f"  Step 2 匹配: {len(result['matches'])} 个匹配")

    if result["matches"]:
        match = result["matches"][0]
        transform = match["recommended_transform"]
        print(f"  Step 3 Transform: Wall B → pos={transform['position_m']}, "
              f"rot={transform['rotation_deg']}")

        # Step 4: 验证
        pos_b = transform["position_m"]
        rot_b = transform["rotation_deg"]
        target_wt = mat4_mul(
            mat4_from_translation(*pos_b),
            mat4_from_rotation_basis(mat3_from_euler_deg(*rot_b)),
        )
        source_conn = next(
            c for c in conn_a if c["connector_id"] == match["source_connector_id"]
        )
        target_conn = next(
            c for c in conn_b if c["connector_id"] == match["target_connector_id"]
        )
        validation = validate_connection(
            source_conn, target_conn, mat4_identity(), target_wt
        )
        print(f"  Step 4 验证: {'✓ 通过' if validation.valid else '✗ 失败'}")
        print(f"\n  结论: Wall B 应放置在 {pos_b}，"
              f"旋转 {rot_b}，连接验证{'通过' if validation.valid else '失败'}")


def main():
    print("\n" + "╔" * 60)
    print("╔  Phase 4 Modular Connectors — 最小集成演示")
    print("╔" * 60)

    demo_geometric_inference()
    demo_explicit_detection()
    demo_compatibility_check()
    demo_matching()
    demo_validation()
    demo_full_pipeline()

    print(f"\n{'='*60}")
    print("  演示完成！所有流程正常工作。")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
