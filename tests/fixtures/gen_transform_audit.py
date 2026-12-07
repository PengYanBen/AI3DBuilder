"""
生成坐标变换审计测试模型：
- Parent (Empty, 旋转 90° around Z)
  - ChildA (Mesh, 非均匀缩放 [2,1,1], 平移 [1,0,0])
    - 单位立方体 (±0.5)
  - ChildB (Mesh, 平移 [0,3,0])
    - 单位立方体 (±0.5)
"""

import bpy
import os
import sys

OUTPUT_PATH = sys.argv[-1]

# 清空场景
bpy.ops.wm.read_factory_settings(use_empty=True)

# 创建 Parent Empty，旋转 90° around Z
parent = bpy.data.objects.new("Parent", None)
parent.empty_display_type = 'PLAIN_AXES'
parent.empty_display_size = 2.0
parent.rotation_euler = (0, 0, 1.5707963267948966)  # 90° around Z
bpy.context.scene.collection.objects.link(parent)

# 创建 ChildA — 非均匀缩放 + 平移
mesh_a = bpy.data.meshes.new("ChildA_Mesh")
child_a = bpy.data.objects.new("ChildA", mesh_a)
child_a.parent = parent
child_a.location = (1, 0, 0)
child_a.scale = (2, 1, 1)
bpy.context.scene.collection.objects.link(child_a)

# 添加单位立方体 (±0.5)
import bmesh
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1.0)  # size=1.0 → vertices at ±0.5
bm.to_mesh(mesh_a)
bm.free()

# 创建 ChildB — 仅平移
mesh_b = bpy.data.meshes.new("ChildB_Mesh")
child_b = bpy.data.objects.new("ChildB", mesh_b)
child_b.parent = parent
child_b.location = (0, 3, 0)
bpy.context.scene.collection.objects.link(child_b)

bm2 = bmesh.new()
bmesh.ops.create_cube(bm2, size=1.0)
bm2.to_mesh(mesh_b)
bm2.free()

# 导出为 GLB (Y-up)
bpy.ops.export_scene.gltf(
    filepath=OUTPUT_PATH,
    export_format='GLB',
    export_yup=True,
    use_selection=False,
)

print(f"Exported to: {OUTPUT_PATH}")
