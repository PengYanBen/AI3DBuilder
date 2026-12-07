"""
用详细导出选项重新导出透明度测试模型
"""
import bpy
import sys

OUTPUT_PATH = sys.argv[-1]

bpy.ops.wm.read_factory_settings(use_empty=True)

# 创建三个材质
for i, (name, color, alpha, blend_method) in enumerate([
    ("MatOpaque", (1, 0, 0, 1), 1.0, "OPAQUE"),
    ("MatMask", (0, 1, 0, 0.5), 0.5, "CLIP"),
    ("MatBlend", (0, 0, 1, 0.3), 0.3, "BLEND"),
]):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Alpha"].default_value = alpha
    mat.blend_method = blend_method
    if blend_method == "CLIP":
        mat.alpha_threshold = 0.5

    bpy.ops.mesh.primitive_plane_add(size=1, location=(i * 2, 0, 0))
    obj = bpy.context.active_object
    obj.name = "Plane_" + name
    obj.data.materials.append(mat)

# 导出时使用所有材质相关选项
bpy.ops.export_scene.gltf(
    filepath=OUTPUT_PATH,
    export_format='GLB',
    export_yup=True,
    use_selection=False,
    export_materials='EXPORT',
    export_attributes=True,
    export_cameras=True,
    export_extras=True,
)

print(f"Exported to: {OUTPUT_PATH}")
