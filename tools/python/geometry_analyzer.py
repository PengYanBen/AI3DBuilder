"""
P1.3 Geometry Analyzer & P1.4 Material Analyzer

通过 Blender 后台 Python 提取几何和材质信息。
"""

import json
import os
import struct
import subprocess
import tempfile
from typing import Dict, List, Optional


BLENDER_EXE = os.environ.get(
    "BLENDER_EXE",
    r"D:\blender-4.5.16-windows-x64\blender-4.5.16-windows-x64\blender.exe"
)

ANALYZER_VERSION = "1.0.0"


def extract_glb_source_materials(file_path: str) -> List[Dict]:
    """
    Part C: 直接解析 GLB 文件中的 glTF JSON，提取源材质数据。
    
    Blender 的 glTF 导入器会部分丢失透明度信息：
    - alphaMode=OPAQUE → blend_method=HASHED (错误)
    - alphaMode=MASK → blend_method=HASHED, Alpha=1.0 (丢失 alpha 值)
    - alphaMode=BLEND → blend_method=BLEND, Alpha=baseColorFactor[3] (部分正确)
    - Base Color Alpha 分量始终被重置为 1.0
    
    此函数绕过 Blender，直接从 GLB 二进制中提取原始 glTF 材质数据。
    """
    ext = file_path.lower().split('.')[-1]
    if ext not in ('glb', 'gltf'):
        return []
    
    if ext == 'glb':
        try:
            with open(file_path, 'rb') as f:
                magic, version, length = struct.unpack('<III', f.read(12))
                if magic != 0x46546C67:  # 'glTF'
                    return []
                chunk_length, chunk_type = struct.unpack('<II', f.read(8))
                if chunk_type != 0x4E4F534A:  # 'JSON'
                    return []
                json_data = f.read(chunk_length).decode('utf-8')
                gltf = json.loads(json_data)
        except (struct.error, json.JSONDecodeError, IOError):
            return []
    else:
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                gltf = json.load(f)
        except (json.JSONDecodeError, IOError):
            return []
    
    source_materials = []
    for mat in gltf.get('materials', []):
        pbr = mat.get('pbrMetallicRoughness', {})
        bcf = pbr.get('baseColorFactor', [1.0, 1.0, 1.0, 1.0])
        info = {
            "name": mat.get('name', ''),
            "alphaMode": mat.get('alphaMode', 'OPAQUE'),
            "alphaCutoff": mat.get('alphaCutoff', 0.5),
            "baseColorFactor": bcf,
            "baseColorAlpha": bcf[3] if len(bcf) >= 4 else 1.0,
            "doubleSided": mat.get('doubleSided', False),
            "metallicFactor": pbr.get('metallicFactor', 1.0),
            "roughnessFactor": pbr.get('roughnessFactor', 1.0),
        }
        source_materials.append(info)
    return source_materials


class AnalyzerError(Exception):
    """分析失败异常"""
    pass


def _build_analyze_script(file_path: str, output_path: str) -> str:
    """构建嵌入参数的 Blender 分析脚本"""
    # 根据源文件格式确定源坐标系
    # glTF/GLB: +Y up, -Z forward (glTF 2.0 规范)
    # FBX: 默认 +Y up (Autodesk 标准)
    # OBJ: 默认 +Y up (Wavefront 标准)
    # Blender 内部: +Z up, -Y forward
    ext = file_path.lower().split('.')[-1]
    if ext in ('glb', 'gltf', 'fbx', 'obj'):
        source_up = "+Y"
        source_forward = "-Z"
        transform_desc = "rotate -90° around X axis (Y→Z, Z→-Y)"
    else:
        source_up = "+Z"
        source_forward = "-Y"
        transform_desc = "none"

    return f'''
import bpy
import json
import math
from mathutils import Vector

FILE_PATH = r"{file_path}"
OUTPUT_PATH = r"{output_path}"

def vector3_to_list(v):
    return [round(v.x, 6), round(v.y, 6), round(v.z, 6)]

def matrix_to_transform(m):
    loc = m.translation
    rot = m.to_euler()
    scale = m.to_scale()
    return {{
        "position": [round(loc.x, 6), round(loc.y, 6), round(loc.z, 6)],
        "rotation_deg": [
            round(math.degrees(rot.x), 6),
            round(math.degrees(rot.y), 6),
            round(math.degrees(rot.z), 6)
        ],
        "scale": [round(scale.x, 6), round(scale.y, 6), round(scale.z, 6)]
    }}

def get_node_path(obj):
    path = obj.name
    parent = obj.parent
    while parent is not None:
        path = parent.name + "/" + path
        parent = parent.parent
    return path

def analyze_geometry(filepath):
    result = {{
        "analyzer_version": "1.0.0",
        "blender_version": bpy.app.version_string,
        "imported": False,
        "error": None,
        "mesh_count": 0,
        "node_count": 0,
        "collision_node_count": 0,
        "nodes": [],
        "materials": [],
        "bounds": None,
        "source_root_transform": None,
        "coordinate_frame": {{
            "up_axis": "{source_up}",
            "forward_axis": "{source_forward}",
            "unit": "meter",
            "bounds_reference": "asset_local",
            "analysis_up_axis": "+Z",
            "analysis_forward_axis": "-Y",
            "source_to_analysis_transform": "{transform_desc}"
        }},
        "warnings": []
    }}
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ext = filepath.lower().split('.')[-1]
        if ext in ('glb', 'gltf'):
            bpy.ops.import_scene.gltf(filepath=filepath)
        elif ext == 'fbx':
            bpy.ops.import_scene.fbx(filepath=filepath)
        elif ext == 'obj':
            bpy.ops.import_scene.obj(filepath=filepath)
        else:
            result["error"] = f"Unsupported extension: .{{ext}}"
            return result
        result["imported"] = True
        all_objects = list(bpy.context.scene.objects)
        result["node_count"] = len(all_objects)
        global_min = Vector((float('inf'), float('inf'), float('inf')))
        global_max = Vector((float('-inf'), float('-inf'), float('-inf')))
        has_mesh = False
        mesh_objects = [obj for obj in all_objects if obj.type == 'MESH']
        result["mesh_count"] = len(mesh_objects)
        for obj in all_objects:
            if 'collision' in obj.name.lower() or 'collider' in obj.name.lower():
                result["collision_node_count"] += 1
        for obj in all_objects:
            # D11: parent-child transform inheritance
            parent_name = obj.parent.name if obj.parent else ""
            inherit_transform = obj.parent is not None
            # D12: transform flags
            scl = obj.matrix_local.to_scale()
            rot = obj.matrix_local.to_euler()
            has_non_uniform_scale = (
                abs(scl.x - scl.y) > 0.001 or
                abs(scl.y - scl.z) > 0.001 or
                abs(scl.x - scl.z) > 0.001
            )
            has_rotation = (
                abs(rot.x) > 0.001 or
                abs(rot.y) > 0.001 or
                abs(rot.z) > 0.001
            )
            node_info = {{
                "node_path": get_node_path(obj),
                "node_type": obj.type,
                "transform": matrix_to_transform(obj.matrix_local),
                "parent_name": parent_name,
                "inherit_transform": inherit_transform,
                "transform_flags": {{
                    "has_non_uniform_scale": has_non_uniform_scale,
                    "has_rotation": has_rotation
                }}
            }}
            if obj.type == 'MESH':
                mesh = obj.data
                node_info["mesh_name"] = mesh.name
                node_info["vertex_count"] = len(mesh.vertices)
                node_info["face_count"] = len(mesh.polygons)
                if len(mesh.vertices) > 0:
                    local_min = Vector((float('inf'), float('inf'), float('inf')))
                    local_max = Vector((float('-inf'), float('-inf'), float('-inf')))
                    for v in mesh.vertices:
                        co = v.co
                        local_min.x = min(local_min.x, co.x)
                        local_min.y = min(local_min.y, co.y)
                        local_min.z = min(local_min.z, co.z)
                        local_max.x = max(local_max.x, co.x)
                        local_max.y = max(local_max.y, co.y)
                        local_max.z = max(local_max.z, co.z)
                    node_info["bounds"] = {{
                        "min": vector3_to_list(local_min),
                        "max": vector3_to_list(local_max),
                        "dimensions": vector3_to_list(local_max - local_min),
                        "reference": "asset_local"
                    }}
                    # D3: pivot info — geometry center and origin offset
                    geom_center = (local_min + local_max) * 0.5
                    node_info["pivot_info"] = {{
                        "geometry_center_local": vector3_to_list(geom_center),
                        "origin_offset_from_center": vector3_to_list(-geom_center)
                    }}
                    world_min = Vector((float('inf'), float('inf'), float('inf')))
                    world_max = Vector((float('-inf'), float('-inf'), float('-inf')))
                    for v in mesh.vertices:
                        world_co = obj.matrix_world @ v.co
                        world_min.x = min(world_min.x, world_co.x)
                        world_min.y = min(world_min.y, world_co.y)
                        world_min.z = min(world_min.z, world_co.z)
                        world_max.x = max(world_max.x, world_co.x)
                        world_max.y = max(world_max.y, world_co.y)
                        world_max.z = max(world_max.z, world_co.z)
                    # D2: per-node world bounds
                    node_info["world_bounds"] = {{
                        "min": vector3_to_list(world_min),
                        "max": vector3_to_list(world_max),
                        "dimensions": vector3_to_list(world_max - world_min),
                        "reference": "asset_local"
                    }}
                    global_min.x = min(global_min.x, world_min.x)
                    global_min.y = min(global_min.y, world_min.y)
                    global_min.z = min(global_min.z, world_min.z)
                    global_max.x = max(global_max.x, world_max.x)
                    global_max.y = max(global_max.y, world_max.y)
                    global_max.z = max(global_max.z, world_max.z)
                    has_mesh = True
                material_indices = []
                for i, mat_slot in enumerate(obj.material_slots):
                    if mat_slot.material is not None:
                        material_indices.append(i)
                node_info["material_indices"] = material_indices
            result["nodes"].append(node_info)
        if has_mesh:
            dims = global_max - global_min
            result["bounds"] = {{
                "min": vector3_to_list(global_min),
                "max": vector3_to_list(global_max),
                "dimensions": vector3_to_list(dims),
                "reference": "asset_local"
            }}
        else:
            result["bounds"] = {{
                "min": [0.0, 0.0, 0.0],
                "max": [0.0, 0.0, 0.0],
                "dimensions": [0.0, 0.0, 0.0],
                "reference": "asset_local"
            }}
            result["warnings"].append("No mesh objects found")
        for obj in mesh_objects:
            for slot_idx, mat_slot in enumerate(obj.material_slots):
                if mat_slot.material is not None:
                    mat = mat_slot.material
                    # D4: 更精确的 material_type 判断
                    mat_type = "Surface"
                    is_transparent = False
                    blend_method = "OPAQUE"
                    if mat.use_nodes:
                        blend_method = str(mat.blend_method)
                        # 查找实际着色器类型
                        for node in mat.node_tree.nodes:
                            if node.type == 'BSDF_PRINCIPLED':
                                mat_type = "PrincipledBSDF"
                                # D4: 检查 Alpha 值判断透明性
                                alpha_input = node.inputs.get("Alpha")
                                if alpha_input and alpha_input.default_value < 0.999:
                                    is_transparent = True
                                # D4: 也检查 Base Color 的 Alpha 分量
                                bc_input = node.inputs.get("Base Color")
                                if bc_input and bc_input.default_value[3] < 0.999:
                                    is_transparent = True
                                break
                            elif node.type == 'BSDF_DIFFUSE':
                                mat_type = "DiffuseBSDF"
                                break
                            elif node.type == 'BSDF_EMISSION':
                                mat_type = "EmissionBSDF"
                                break
                            elif node.type == 'BSDF_GLASS':
                                mat_type = "GlassBSDF"
                                is_transparent = True
                                break
                            elif node.type == 'MIX_SHADER':
                                mat_type = "MixShader"
                                break
                        else:
                            mat_type = "NodeBased"
                    mat_info = {{
                        "slot_index": slot_idx,
                        "material_name": mat.name,
                        "material_type": mat_type,
                        "is_transparent": is_transparent,
                        "blend_method": blend_method,
                        "texture_paths": [],
                        "texture_info": [],
                        "warnings": []
                    }}
                    if mat.use_nodes:
                        for node in mat.node_tree.nodes:
                            if node.type == 'TEX_IMAGE':
                                tex_info = {{
                                    "node_name": node.name,
                                    "status": "ok",
                                    "image_name": "",
                                    "filepath": "",
                                    "is_packed": False
                                }}
                                if node.image is None:
                                    # D5: TEX_IMAGE 节点没有关联 image
                                    tex_info["status"] = "missing_image"
                                    mat_info["warnings"].append(
                                        "Texture node '" + node.name +
                                        "' has no image assigned"
                                    )
                                else:
                                    tex_info["image_name"] = node.image.name
                                    tex_info["is_packed"] = (
                                        node.image.packed_file is not None
                                    )
                                    if tex_info["is_packed"]:
                                        # D5: 嵌入纹理
                                        tex_info["status"] = "packed"
                                    elif node.image.filepath:
                                        img_path = node.image.filepath
                                        tex_info["filepath"] = img_path
                                        # D5: 检查文件是否存在
                                        import os.path as _ospath
                                        if not _ospath.isfile(img_path):
                                            tex_info["status"] = "invalid_path"
                                            mat_info["warnings"].append(
                                                "Texture path does not exist: " +
                                                img_path
                                            )
                                        else:
                                            mat_info["texture_paths"].append(img_path)
                                    else:
                                        tex_info["status"] = "missing_image"
                                        mat_info["warnings"].append(
                                            "Texture node '" + node.name +
                                            "' has image with no filepath"
                                        )
                                mat_info["texture_info"].append(tex_info)
                    result["materials"].append(mat_info)
        root_objects = [obj for obj in all_objects if obj.parent is None]
        if root_objects:
            root_obj = root_objects[0]
            result["source_root_transform"] = matrix_to_transform(root_obj.matrix_world)
        else:
            result["source_root_transform"] = {{
                "position": [0.0, 0.0, 0.0],
                "rotation_deg": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0]
            }}
        return result
    except Exception as e:
        result["error"] = str(e)
        return result

result = analyze_geometry(FILE_PATH)
with open(OUTPUT_PATH, 'w', encoding='utf-8') as f:
    json.dump(result, f, indent=2)
print("ANALYZE_RESULT:" + json.dumps(result))
'''


def analyze_asset(file_path: str, timeout: int = 120) -> Dict:
    """
    使用 Blender 后台模式分析模型文件的几何和材质信息。
    """
    if not os.path.isfile(BLENDER_EXE):
        raise AnalyzerError(f"Blender not found at: {BLENDER_EXE}")

    if not os.path.isfile(file_path):
        raise AnalyzerError(f"File not found: {file_path}")

    output_fd, output_path = tempfile.mkstemp(suffix='.json')
    os.close(output_fd)

    script_fd, script_path = tempfile.mkstemp(suffix='.py')
    os.close(script_fd)

    try:
        script_content = _build_analyze_script(file_path, output_path)
        with open(script_path, 'w', encoding='utf-8') as f:
            f.write(script_content)

        cmd = [BLENDER_EXE, "--background", "--python", script_path]

        result = subprocess.run(
            cmd, capture_output=True, timeout=timeout,
            encoding='utf-8', errors='replace'
        )

        analysis_result = None
        stdout_text = result.stdout or ""
        for line in stdout_text.split("\n"):
            if line.startswith("ANALYZE_RESULT:"):
                analysis_result = json.loads(line[len("ANALYZE_RESULT:"):])
                break

        if analysis_result is None and os.path.isfile(output_path):
            with open(output_path, 'r', encoding='utf-8') as f:
                content = f.read().strip()
                if content:
                    analysis_result = json.loads(content)

        if analysis_result is None:
            raise AnalyzerError(
                f"Failed to get analysis result. "
                f"STDOUT: {result.stdout[:500]}, "
                f"STDERR: {result.stderr[:500]}"
            )

        if not analysis_result.get("imported", False):
            error_msg = analysis_result.get("error", "Unknown analysis error")
            raise AnalyzerError(error_msg)

        # Part C: 提取源 GLB 材质数据（绕过 Blender 导入器丢失的透明度信息）
        source_materials = extract_glb_source_materials(file_path)
        if source_materials:
            analysis_result["source_materials"] = source_materials

        return analysis_result

    except subprocess.TimeoutExpired:
        raise AnalyzerError(f"Blender analysis timed out after {timeout}s")
    finally:
        for tmp_file in [output_path, script_path]:
            try:
                if os.path.isfile(tmp_file):
                    os.unlink(tmp_file)
            except Exception:
                pass
