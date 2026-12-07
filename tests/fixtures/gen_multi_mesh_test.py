"""
生成多 Mesh 测试资产 — 用于验证 D10 (多 Mesh 3D 预览)

创建一个灯塔结构，包含4个独立 Mesh 对象：
  Base (底座) → Pillar (立柱) → Platform (平台) → Top (顶部装饰)

要求：
  - 每个对象拥有独立 Mesh
  - 对象之间存在明确的位置差异
  - 至少使用两种不同材质
  - 保留合理的父子层级
  - 不合并 Mesh
"""

import bpy
import math
import os
import sys

OUTPUT_PATH = r"D:\godotLearn\AI3DEnvironmentBuilder\data\source\_validation_test\multi_mesh_test.glb"


def clear_scene():
    """清空场景"""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def create_material(name, color, metallic=0.0, roughness=0.5):
    """创建 Principled BSDF 材质"""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
    return mat


def export_glb(filepath):
    """导出为 GLB"""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=filepath,
        export_format='GLB',
        export_apply=True,
        export_yup=True,
    )


def build_multi_mesh_model():
    """构建多 Mesh 灯塔模型"""
    clear_scene()

    # 创建两种材质
    mat_concrete = create_material("ConcreteMat", (0.6, 0.6, 0.55, 1.0), metallic=0.0, roughness=0.7)
    mat_metal = create_material("RedMetalMat", (0.7, 0.15, 0.1, 1.0), metallic=0.8, roughness=0.3)

    # 创建根 Empty 节点
    root = bpy.data.objects.new("Lighthouse", None)
    bpy.context.scene.collection.objects.link(root)

    # 1. Base — 圆柱形底座 (radius=1.0, height=0.3)
    bpy.ops.mesh.primitive_cylinder_add(radius=1.0, depth=0.3, location=(0, 0, 0.15))
    base = bpy.context.active_object
    base.name = "Base"
    base.parent = root
    base.data.materials.append(mat_concrete)

    # 2. Pillar — 圆柱形立柱 (radius=0.3, height=2.0)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.3, depth=2.0, location=(0, 0, 1.3))
    pillar = bpy.context.active_object
    pillar.name = "Pillar"
    pillar.parent = root
    pillar.data.materials.append(mat_metal)

    # 3. Platform — 圆盘平台 (radius=0.8, height=0.2)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.8, depth=0.2, location=(0, 0, 2.4))
    platform = bpy.context.active_object
    platform.name = "Platform"
    platform.parent = root
    platform.data.materials.append(mat_concrete)

    # 4. Top — 球形顶部装饰 (radius=0.4)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.4, location=(0, 0, 2.9))
    top = bpy.context.active_object
    top.name = "Top"
    top.parent = root
    top.data.materials.append(mat_metal)

    # 打印场景结构供验证
    print("=== Scene Structure ===")
    for obj in bpy.data.objects:
        parent_name = obj.parent.name if obj.parent else "None"
        mesh_name = obj.data.name if obj.type == 'MESH' else "N/A"
        mat_names = [m.name for m in obj.data.materials] if obj.type == 'MESH' else []
        print(f"  {obj.name} (type={obj.type}, parent={parent_name}, mesh={mesh_name}, mats={mat_names})")

    export_glb(OUTPUT_PATH)
    print(f"GLB exported to: {OUTPUT_PATH}")
    print(f"File size: {os.path.getsize(OUTPUT_PATH)} bytes")


if __name__ == "__main__":
    build_multi_mesh_model()
    print("MULTI_MESH_GENERATION_COMPLETE")
