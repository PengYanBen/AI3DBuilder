"""
Phase 5 — 演示场景

三个演示 Recipe 场景：
1. 两段墙体连接：验证最基本的 Connector 匹配和 Transform
2. 四面墙组合：验证多个资产连续组合
3. 墙体 + 地板组合：验证不同资产类型的兼容和组合

演示数据使用合成 Manifest，但必须经过真实 ConnectorService 和 Scene Composer。
"""

import os
import sys
import json
import tempfile

sys.path.insert(
    0,
    os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."),
)

from manifest_repository import ManifestRepository
from manifest_writer import create_manifest_record
from connector.service import ConnectorService
from recipe.models import (
    Recipe, RecipeModule, Placement, ConnectorConstraint,
    PlacementMode, ModuleRole,
)
from recipe.repository import RecipeRepository
from recipe.composer import SceneComposer
from recipe.composition_result import CompositionStatus, ConnectionStatus


# ========================================================================
# 合成 Manifest 辅助函数
# ========================================================================

def _set_classification(record, subcategory):
    """设置 classification，使几何推断能识别资产类型"""
    record["classification"]["category"] = "architecture"
    record["classification"]["subcategory"] = subcategory
    record["classification"]["confidence"] = 1.0
    record["classification"]["provenance"] = "rules"
    record["classification"]["needs_review"] = False
    return record


def make_wall_manifest(
    manifest_repo, asset_suffix="a", sha256_prefix="a",
    dimensions=(4.0, 0.25, 3.0),
):
    """创建墙体资产 Manifest 并保存到 Repository"""
    dx, dy, dz = dimensions
    analysis_result = {
        "status": "succeeded",
        "analyzer_version": "1.0.0",
        "coordinate_frame": {
            "up_axis": "+Z",
            "forward_axis": "-Y",
            "unit": "meter",
            "bounds_reference": "asset_local",
        },
        "source_root_transform": {
            "position": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        },
        "bounds": {
            "min": [-dx / 2, -dy / 2, 0.0],
            "max": [dx / 2, dy / 2, dz],
            "dimensions": [dx, dy, dz],
        },
        "mesh_count": 1,
        "node_count": 2,
        "collision_node_count": 0,
        "nodes": [
            {"name": "Wall", "vertex_count": 24, "face_count": 12}
        ],
        "materials": [
            {"name": "Material", "alpha_mode": "OPAQUE", "texture_count": 0}
        ],
        "warnings": [],
    }
    record = create_manifest_record(
        library_id="demo_lib",
        relative_path=f"models/wall_{asset_suffix}.glb",
        extension=".glb",
        sha256=sha256_prefix * 64,
        file_size_bytes=1024,
        analysis_result=analysis_result,
    )
    _set_classification(record, "wall")
    manifest_repo.crud.create(record)
    return record["asset_id"]


def make_floor_manifest(
    manifest_repo, asset_suffix="a", sha256_prefix="c",
    dimensions=(4.0, 3.0, 0.1),
):
    """创建地板资产 Manifest 并保存到 Repository"""
    dx, dy, dz = dimensions
    analysis_result = {
        "status": "succeeded",
        "analyzer_version": "1.0.0",
        "coordinate_frame": {
            "up_axis": "+Z",
            "forward_axis": "-Y",
            "unit": "meter",
            "bounds_reference": "asset_local",
        },
        "source_root_transform": {
            "position": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        },
        "bounds": {
            "min": [0.0, 0.0, -dz / 2],
            "max": [dx, dy, dz / 2],
            "dimensions": [dx, dy, dz],
        },
        "mesh_count": 1,
        "node_count": 2,
        "collision_node_count": 0,
        "nodes": [
            {"name": "Floor", "vertex_count": 6, "face_count": 2}
        ],
        "materials": [
            {"name": "Material", "alpha_mode": "OPAQUE", "texture_count": 0}
        ],
        "warnings": [],
    }
    record = create_manifest_record(
        library_id="demo_lib",
        relative_path=f"models/floor_{asset_suffix}.glb",
        extension=".glb",
        sha256=sha256_prefix * 64,
        file_size_bytes=1024,
        analysis_result=analysis_result,
    )
    _set_classification(record, "floor")
    manifest_repo.crud.create(record)
    return record["asset_id"]


def add_manual_connectors(manifest_repo, asset_id, connectors):
    """为资产添加手动 Connector 数据"""
    manifest_repo.crud.update(asset_id, {"connectors": connectors})


def make_wall_connectors(dimensions=(4.0, 0.25, 3.0)):
    """创建墙体标准 Connector 数据（left_edge + right_edge）"""
    dx, dy, dz = dimensions
    return [
        {
            "connector_id": "left_edge",
            "type": "wall_edge",
            "local_position": [-dx / 2, 0.0, dz / 2],
            "local_rotation_deg": [0.0, 90.0, 0.0],
            "provenance": "manual",
            "confidence": 1.0,
            "review_status": "approved",
            "compatibility_tags": ["wall"],
            "profile": {"width_m": dy, "height_m": dz, "depth_m": 0.2},
        },
        {
            "connector_id": "right_edge",
            "type": "wall_edge",
            "local_position": [dx / 2, 0.0, dz / 2],
            "local_rotation_deg": [0.0, -90.0, 0.0],
            "provenance": "manual",
            "confidence": 1.0,
            "review_status": "approved",
            "compatibility_tags": ["wall"],
            "profile": {"width_m": dy, "height_m": dz, "depth_m": 0.2},
        },
        {
            "connector_id": "bottom_edge",
            "type": "wall_bottom",
            "local_position": [0.0, 0.0, 0.0],
            "local_rotation_deg": [0.0, 0.0, 0.0],
            "provenance": "manual",
            "confidence": 1.0,
            "review_status": "approved",
            "compatibility_tags": ["wall"],
            "profile": {"width_m": dx, "height_m": dy, "depth_m": 0.2},
        },
    ]


def make_floor_connectors(dimensions=(4.0, 3.0, 0.1)):
    """创建地板标准 Connector 数据（floor_edge + top_surface）"""
    dx, dy, dz = dimensions
    return [
        {
            "connector_id": "edge_y0",
            "type": "floor_edge",
            "local_position": [dx / 2, 0.0, 0.0],
            "local_rotation_deg": [0.0, 0.0, 0.0],
            "provenance": "manual",
            "confidence": 1.0,
            "review_status": "approved",
            "compatibility_tags": ["floor"],
            "profile": {"width_m": dx, "height_m": dz, "depth_m": 0.2},
        },
        {
            "connector_id": "edge_y_max",
            "type": "floor_edge",
            "local_position": [dx / 2, dy, 0.0],
            "local_rotation_deg": [0.0, 180.0, 0.0],
            "provenance": "manual",
            "confidence": 1.0,
            "review_status": "approved",
            "compatibility_tags": ["floor"],
            "profile": {"width_m": dx, "height_m": dz, "depth_m": 0.2},
        },
        {
            "connector_id": "top_surface",
            "type": "generic_attach",
            "local_position": [dx / 2, dy / 2, dz / 2],
            "local_rotation_deg": [180.0, 0.0, 0.0],
            "provenance": "manual",
            "confidence": 1.0,
            "review_status": "approved",
            "compatibility_tags": ["floor", "wall"],
        },
    ]


# ========================================================================
# 演示场景
# ========================================================================

def demo_1_two_walls():
    """
    演示 1：两段墙体连接

    - Wall A（根模块）：explicit placement，放在原点
    - Wall B：connector_attach，通过 right_edge → left_edge 连接到 Wall A
    """
    tmpdir = tempfile.mkdtemp(prefix="demo1_")
    manifest_dir = os.path.join(tmpdir, "manifests")
    recipe_dir = os.path.join(tmpdir, "recipes")
    db_path = os.path.join(tmpdir, "test.db")

    os.makedirs(manifest_dir, exist_ok=True)
    os.makedirs(recipe_dir, exist_ok=True)

    # 初始化 Repositories
    manifest_repo = ManifestRepository(manifest_dir, db_path)
    manifest_repo.init()
    recipe_repo = RecipeRepository(recipe_dir, db_path)
    recipe_repo.init()

    # 创建资产
    wall_a_id = make_wall_manifest(manifest_repo, "a", "a")
    wall_b_id = make_wall_manifest(manifest_repo, "b", "b")

    # 添加 Connector
    add_manual_connectors(manifest_repo, wall_a_id, make_wall_connectors())
    add_manual_connectors(manifest_repo, wall_b_id, make_wall_connectors())

    # 创建 Recipe
    recipe_data = {
        "schema_version": "1.0",
        "recipe_id": "demo_two_walls_v1",
        "display_name": "Two Walls Connection Demo",
        "description": "最基本的 Connector 匹配：两段墙体通过 right_edge → left_edge 连接",
        "category": "building",
        "version": "1.0.0",
        "coordinate_frame": "godot_y_up_meters",
        "root_module_id": "wall_a",
        "modules": [
            {
                "module_id": "wall_a",
                "asset_id": wall_a_id,
                "placement": {
                    "mode": "explicit",
                    "position_m": [0.0, 0.0, 0.0],
                    "rotation_deg": [0.0, 0.0, 0.0],
                    "scale": [1.0, 1.0, 1.0],
                },
                "role": "wall",
            },
            {
                "module_id": "wall_b",
                "asset_id": wall_b_id,
                "placement": {
                    "mode": "connector_attach",
                    "source_connector_id": "left_edge",
                    "target_connector_id": "right_edge",
                },
                "role": "wall",
                "connector_constraints": [
                    {
                        "source_connector_id": "left_edge",
                        "target_module_id": "wall_a",
                        "target_connector_id": "right_edge",
                    }
                ],
            },
        ],
    }
    recipe_repo.create(recipe_data)

    # 执行组合
    composer = SceneComposer(recipe_repo, manifest_repo)
    result = composer.compose("demo_two_walls_v1")

    return result, tmpdir


def demo_2_four_walls():
    """
    演示 2：四面墙组合

    - Wall A（根模块）：explicit placement
    - Wall B：connector_attach 到 Wall A 的 right_edge
    - Wall C：connector_attach 到 Wall B 的 right_edge
    - Wall D：connector_attach 到 Wall C 的 right_edge
    """
    tmpdir = tempfile.mkdtemp(prefix="demo2_")
    manifest_dir = os.path.join(tmpdir, "manifests")
    recipe_dir = os.path.join(tmpdir, "recipes")
    db_path = os.path.join(tmpdir, "test.db")

    os.makedirs(manifest_dir, exist_ok=True)
    os.makedirs(recipe_dir, exist_ok=True)

    manifest_repo = ManifestRepository(manifest_dir, db_path)
    manifest_repo.init()
    recipe_repo = RecipeRepository(recipe_dir, db_path)
    recipe_repo.init()

    # 创建 4 个墙体资产
    wall_ids = []
    for i in range(4):
        wid = make_wall_manifest(
            manifest_repo,
            asset_suffix=chr(ord("a") + i),
            sha256_prefix=chr(ord("a") + i),
        )
        add_manual_connectors(manifest_repo, wid, make_wall_connectors())
        wall_ids.append(wid)

    # 创建 Recipe
    modules = [
        {
            "module_id": "wall_a",
            "asset_id": wall_ids[0],
            "placement": {
                "mode": "explicit",
                "position_m": [0.0, 0.0, 0.0],
                "rotation_deg": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
            },
            "role": "wall",
        }
    ]

    # Wall B → Wall A right_edge
    modules.append({
        "module_id": "wall_b",
        "asset_id": wall_ids[1],
        "placement": {
            "mode": "connector_attach",
            "source_connector_id": "left_edge",
            "target_connector_id": "right_edge",
        },
        "role": "wall",
        "connector_constraints": [{
            "source_connector_id": "left_edge",
            "target_module_id": "wall_a",
            "target_connector_id": "right_edge",
        }],
    })

    # Wall C → Wall B right_edge
    modules.append({
        "module_id": "wall_c",
        "asset_id": wall_ids[2],
        "placement": {
            "mode": "connector_attach",
            "source_connector_id": "left_edge",
            "target_connector_id": "right_edge",
        },
        "role": "wall",
        "connector_constraints": [{
            "source_connector_id": "left_edge",
            "target_module_id": "wall_b",
            "target_connector_id": "right_edge",
        }],
    })

    # Wall D → Wall C right_edge
    modules.append({
        "module_id": "wall_d",
        "asset_id": wall_ids[3],
        "placement": {
            "mode": "connector_attach",
            "source_connector_id": "left_edge",
            "target_connector_id": "right_edge",
        },
        "role": "wall",
        "connector_constraints": [{
            "source_connector_id": "left_edge",
            "target_module_id": "wall_c",
            "target_connector_id": "right_edge",
        }],
    })

    recipe_data = {
        "schema_version": "1.0",
        "recipe_id": "demo_four_walls_v1",
        "display_name": "Four Walls Composition Demo",
        "description": "多个资产连续组合：四面墙依次连接",
        "category": "building",
        "version": "1.0.0",
        "coordinate_frame": "godot_y_up_meters",
        "root_module_id": "wall_a",
        "modules": modules,
    }
    recipe_repo.create(recipe_data)

    composer = SceneComposer(recipe_repo, manifest_repo)
    result = composer.compose("demo_four_walls_v1")

    return result, tmpdir


def demo_3_wall_and_floor():
    """
    演示 3：墙体 + 地板组合

    - Floor（根模块）：explicit placement
    - Wall：connector_attach 到 Floor 的 edge
    """
    tmpdir = tempfile.mkdtemp(prefix="demo3_")
    manifest_dir = os.path.join(tmpdir, "manifests")
    recipe_dir = os.path.join(tmpdir, "recipes")
    db_path = os.path.join(tmpdir, "test.db")

    os.makedirs(manifest_dir, exist_ok=True)
    os.makedirs(recipe_dir, exist_ok=True)

    manifest_repo = ManifestRepository(manifest_dir, db_path)
    manifest_repo.init()
    recipe_repo = RecipeRepository(recipe_dir, db_path)
    recipe_repo.init()

    # 创建资产
    floor_id = make_floor_manifest(manifest_repo, "a", "c")
    wall_id = make_wall_manifest(manifest_repo, "a", "a")

    # 添加 Connector
    add_manual_connectors(manifest_repo, floor_id, make_floor_connectors())
    add_manual_connectors(manifest_repo, wall_id, make_wall_connectors())

    # 创建 Recipe
    recipe_data = {
        "schema_version": "1.0",
        "recipe_id": "demo_wall_floor_v1",
        "display_name": "Wall + Floor Composition Demo",
        "description": "不同资产类型组合：墙体连接到地板边缘",
        "category": "building",
        "version": "1.0.0",
        "coordinate_frame": "godot_y_up_meters",
        "root_module_id": "floor",
        "modules": [
            {
                "module_id": "floor",
                "asset_id": floor_id,
                "placement": {
                    "mode": "explicit",
                    "position_m": [0.0, 0.0, 0.0],
                    "rotation_deg": [0.0, 0.0, 0.0],
                    "scale": [1.0, 1.0, 1.0],
                },
                "role": "floor",
            },
            {
                "module_id": "wall",
                "asset_id": wall_id,
                "placement": {
                    "mode": "connector_attach",
                    "source_connector_id": "bottom_edge",
                    "target_connector_id": "top_surface",
                },
                "role": "wall",
                "connector_constraints": [{
                    "source_connector_id": "bottom_edge",
                    "target_module_id": "floor",
                    "target_connector_id": "top_surface",
                }],
            },
        ],
    }
    recipe_repo.create(recipe_data)

    composer = SceneComposer(recipe_repo, manifest_repo)
    result = composer.compose("demo_wall_floor_v1")

    return result, tmpdir


# ========================================================================
# 主入口
# ========================================================================

def run_all_demos():
    """运行所有三个演示场景"""
    import shutil

    demos = [
        ("Demo 1: Two Walls", demo_1_two_walls),
        ("Demo 2: Four Walls", demo_2_four_walls),
        ("Demo 3: Wall + Floor", demo_3_wall_and_floor),
    ]

    for name, demo_fn in demos:
        print(f"\n{'=' * 60}")
        print(f"  {name}")
        print(f"{'=' * 60}")

        result, tmpdir = demo_fn()

        print(f"\nStatus: {result.status}")
        print(f"Placements: {len(result.placements)}")
        for p in result.placements:
            print(f"  - {p.module_id} ({p.role}): "
                  f"pos={p.position}, rot={p.rotation}")

        print(f"\nConnections: {len(result.connections)}")
        for c in result.connections:
            print(f"  - {c.source_module_id}.{c.source_connector_id} → "
                  f"{c.target_module_id}.{c.target_connector_id} "
                  f"[{c.status}] score={c.match_score:.4f}")
            if c.error:
                print(f"    Error: {c.error}")

        if result.issues:
            print(f"\nIssues: {len(result.issues)}")
            for i in result.issues:
                print(f"  - [{i.severity}] {i.code}: {i.message}")

        stats = result.to_dict().get("statistics", {})
        print(f"\nStatistics: {stats}")

        # 清理
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    run_all_demos()
