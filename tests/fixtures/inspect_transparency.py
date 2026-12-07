"""
直接检查 Blender 导入 GLB 后的材质细节：
- Principled BSDF 的 Alpha 输入值
- Base Color 的 Alpha 分量
- blend_method
- alpha_threshold
"""
import bpy
import json
import sys

GLB_PATH = sys.argv[-1]

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=GLB_PATH)

materials_info = []
for mat in bpy.data.materials:
    info = {
        "name": mat.name,
        "blend_method": str(mat.blend_method),
        "alpha_threshold": mat.alpha_threshold if hasattr(mat, 'alpha_threshold') else None,
        "use_nodes": mat.use_nodes,
    }
    if mat.use_nodes:
        for node in mat.node_tree.nodes:
            if node.type == 'BSDF_PRINCIPLED':
                alpha_input = node.inputs.get("Alpha")
                bc_input = node.inputs.get("Base Color")
                if alpha_input:
                    info["alpha_default_value"] = alpha_input.default_value
                if bc_input:
                    info["base_color_default_value"] = list(bc_input.default_value)
                break
    materials_info.append(info)

print("MATERIAL_DETAIL:" + json.dumps(materials_info, indent=2))
