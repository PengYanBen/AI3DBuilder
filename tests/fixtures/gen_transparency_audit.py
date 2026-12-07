"""
生成透明度审计测试模型：
- Material A: alphaMode=OPAQUE, baseColorFactor=[1,0,0,1]
- Material B: alphaMode=MASK, alphaCutoff=0.5, baseColorFactor=[0,1,0,0.5]
- Material C: alphaMode=BLEND, baseColorFactor=[0,0,1,0.3]
"""

import bpy
import os
import sys

OUTPUT_PATH = sys.argv[-1]

# 清空场景
bpy.ops.wm.read_factory_settings(use_empty=True)

# 创建三个平面，各自带有不同透明度材质
for i, (name, color, alpha, blend_method) in enumerate([
    ("MatOpaque", (1, 0, 0, 1), 1.0, "OPAQUE"),
    ("MatMask", (0, 1, 0, 0.5), 0.5, "CLIP"),
    ("MatBlend", (0, 0, 1, 0.3), 0.3, "BLEND"),
]):
    # 创建材质
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Alpha"].default_value = alpha
    mat.blend_method = blend_method
    if blend_method == "MASK":
        mat.alpha_threshold = 0.5

    # 创建平面
    bpy.ops.mesh.primitive_plane_add(size=1, location=(i * 2, 0, 0))
    obj = bpy.context.active_object
    obj.name = "Plane_" + name
    obj.data.materials.append(mat)

# 导出为 GLB (Y-up)
bpy.ops.export_scene.gltf(
    filepath=OUTPUT_PATH,
    export_format='GLB',
    export_yup=True,
    use_selection=False,
)

print(f"Exported to: {OUTPUT_PATH}")
