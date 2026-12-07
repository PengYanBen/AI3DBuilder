"""
P1.5 Thumbnail Renderer - 生成 Front、Side、Top、Perspective 四个预览角度

渲染失败不能导致几何分析失败。
"""

import json
import os
import subprocess
import tempfile
from typing import Dict


BLENDER_EXE = os.environ.get(
    "BLENDER_EXE",
    r"D:\blender-4.5.16-windows-x64\blender-4.5.16-windows-x64\blender.exe"
)

THUMBNAIL_VERSION = "1.0.0"


class ThumbnailError(Exception):
    """缩略图渲染失败异常"""
    pass


def _build_thumbnail_script(file_path: str, output_dir: str,
                            basename: str, output_json: str) -> str:
    """构建嵌入参数的 Blender 缩略图渲染脚本"""
    return f'''
import bpy
import json
import math
import os
from mathutils import Vector

FILE_PATH = r"{file_path}"
OUTPUT_DIR = r"{output_dir}"
BASENAME = r"{basename}"
OUTPUT_JSON = r"{output_json}"

def setup_world_ambient(scene):
    """设置世界环境光，确保所有面都有基本可见度"""
    if scene.world is None:
        scene.world = bpy.data.worlds.new("ThumbnailWorld")
    scene.world.use_nodes = True
    nt = scene.world.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()
    bg_node = nodes.new('ShaderNodeBackground')
    bg_node.inputs['Color'].default_value = (0.35, 0.35, 0.35, 1.0)
    bg_node.inputs['Strength'].default_value = 0.8
    output_node = nodes.new('ShaderNodeOutputWorld')
    links.new(bg_node.outputs['Background'], output_node.inputs['Surface'])

def ensure_default_material(scene):
    """为没有材质的网格对象添加默认灰色材质"""
    default_mat = None
    for obj in scene.objects:
        if obj.type == 'MESH' and not obj.data.materials:
            if default_mat is None:
                default_mat = bpy.data.materials.new(name="ThumbnailDefaultMat")
                default_mat.use_nodes = True
                mnt = default_mat.node_tree
                mnodes = mnt.nodes
                mlinks = mnt.links
                mnodes.clear()
                bsdf = mnodes.new('ShaderNodeBsdfPrincipled')
                bsdf.inputs['Base Color'].default_value = (0.8, 0.8, 0.8, 1.0)
                bsdf.inputs['Roughness'].default_value = 0.5
                mout = mnodes.new('ShaderNodeOutputMaterial')
                mlinks.new(bsdf.outputs['BSDF'], mout.inputs['Surface'])
            obj.data.materials.append(default_mat)

def direction_to_euler(direction):
    """将方向向量转换为 Euler 旋转，使 SUN light（默认指向 -Z）指向给定方向"""
    default_dir = Vector((0, 0, -1))
    target_dir = Vector(direction).normalized()
    quat = default_dir.rotation_difference(target_dir)
    return quat.to_euler()

def setup_camera_and_render(scene, camera_location, camera_rotation,
                            output_path, resolution=(256, 256),
                            ortho_scale=3.0, light_direction=(0, 1, -0.5)):
    cam_data = bpy.data.cameras.new(name="ThumbnailCam")
    cam_data.type = 'ORTHO'
    cam_data.ortho_scale = ortho_scale
    cam_obj = bpy.data.objects.new("ThumbnailCam", cam_data)
    scene.collection.objects.link(cam_obj)
    cam_obj.location = camera_location
    cam_obj.rotation_euler = camera_rotation
    scene.camera = cam_obj
    light_data = bpy.data.lights.new(name="ThumbnailLight", type='SUN')
    light_data.energy = 5.0
    light_obj = bpy.data.objects.new("ThumbnailLight", light_data)
    light_obj.rotation_euler = direction_to_euler(light_direction)
    scene.collection.objects.link(light_obj)
    scene.render.resolution_x = resolution[0]
    scene.render.resolution_y = resolution[1]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.filepath = output_path
    engines = [e.identifier for e in
               bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items]
    if 'BLENDER_EEVEE_NEXT' in engines:
        scene.render.engine = 'BLENDER_EEVEE_NEXT'
    else:
        scene.render.engine = 'BLENDER_EEVEE'
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam_obj, do_unlink=True)
    bpy.data.objects.remove(light_obj, do_unlink=True)
    bpy.data.cameras.remove(cam_data)
    bpy.data.lights.remove(light_data)

def render_thumbnails(filepath, output_dir, basename):
    result = {{
        "thumbnail_version": "1.0.0",
        "rendered": False,
        "error": None,
        "thumbnails": {{}},
        "camera_profile": "four_view_ortho",
        "ortho_scale": None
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
        global_min = Vector((float('inf'), float('inf'), float('inf')))
        global_max = Vector((float('-inf'), float('-inf'), float('-inf')))
        has_mesh = False
        for obj in bpy.context.scene.objects:
            if obj.type == 'MESH':
                for v in obj.data.vertices:
                    world_co = obj.matrix_world @ v.co
                    global_min.x = min(global_min.x, world_co.x)
                    global_min.y = min(global_min.y, world_co.y)
                    global_min.z = min(global_min.z, world_co.z)
                    global_max.x = max(global_max.x, world_co.x)
                    global_max.y = max(global_max.y, world_co.y)
                    global_max.z = max(global_max.z, world_co.z)
                    has_mesh = True
        if not has_mesh:
            result["error"] = "No mesh objects to render"
            return result
        center = (global_min + global_max) / 2
        size = global_max - global_min
        max_dim = max(size.x, size.y, size.z, 0.001)
        cam_dist = max_dim * 3.0
        # D6: 动态计算 ortho_scale，留 20% 边距确保模型完全可见
        ortho_scale = max_dim * 1.2
        result["ortho_scale"] = ortho_scale
        os.makedirs(output_dir, exist_ok=True)
        scene = bpy.context.scene
        setup_world_ambient(scene)
        ensure_default_material(scene)

        # Front view: 相机在 -Y，光从 -Y+Z 方向照射（相机侧上方）
        front_path = os.path.join(output_dir, f"{{basename}}_front.png")
        setup_camera_and_render(
            scene,
            (center.x, center.y - cam_dist, center.z),
            (math.radians(90), 0, 0),
            front_path,
            ortho_scale=ortho_scale,
            light_direction=(0, 0.87, -0.5)
        )
        if os.path.isfile(front_path):
            result["thumbnails"]["front"] = front_path

        # Side view: 相机在 +X，光从 +X+Z 方向照射（相机侧上方）
        side_path = os.path.join(output_dir, f"{{basename}}_side.png")
        setup_camera_and_render(
            scene,
            (center.x + cam_dist, center.y, center.z),
            (math.radians(90), 0, math.radians(-90)),
            side_path,
            ortho_scale=ortho_scale,
            light_direction=(-0.87, 0, -0.5)
        )
        if os.path.isfile(side_path):
            result["thumbnails"]["side"] = side_path

        # Top view: 相机在 +Z，光从 +X+Y 方向照射（相机侧方）
        top_path = os.path.join(output_dir, f"{{basename}}_top.png")
        setup_camera_and_render(
            scene,
            (center.x, center.y, center.z + cam_dist),
            (0, 0, 0),
            top_path,
            ortho_scale=ortho_scale,
            light_direction=(-0.5, -0.5, -0.7)
        )
        if os.path.isfile(top_path):
            result["thumbnails"]["top"] = top_path

        # Perspective view: 相机在 +X-Y+Z，光从相机侧上方照射
        persp_path = os.path.join(output_dir, f"{{basename}}_perspective.png")
        cam_data = bpy.data.cameras.new(name="ThumbnailPerspCam")
        cam_data.type = 'PERSP'
        cam_data.lens = 50.0
        cam_obj = bpy.data.objects.new("ThumbnailPerspCam", cam_data)
        scene.collection.objects.link(cam_obj)
        cam_obj.location = (center.x + cam_dist * 0.7,
                            center.y - cam_dist * 0.7,
                            center.z + cam_dist * 0.5)
        cam_obj.rotation_euler = (math.radians(60), 0, math.radians(45))
        scene.camera = cam_obj
        light_data = bpy.data.lights.new(name="ThumbnailPerspLight", type='SUN')
        light_data.energy = 5.0
        light_obj = bpy.data.objects.new("ThumbnailPerspLight", light_data)
        light_obj.rotation_euler = direction_to_euler((-0.4, 0.4, -0.8))
        scene.collection.objects.link(light_obj)
        scene.render.resolution_x = 256
        scene.render.resolution_y = 256
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = 'PNG'
        scene.render.image_settings.color_mode = 'RGBA'
        scene.render.filepath = persp_path
        engines = [e.identifier for e in
                   bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items]
        if 'BLENDER_EEVEE_NEXT' in engines:
            scene.render.engine = 'BLENDER_EEVEE_NEXT'
        else:
            scene.render.engine = 'BLENDER_EEVEE'
        bpy.ops.render.render(write_still=True)
        if os.path.isfile(persp_path):
            result["thumbnails"]["perspective"] = persp_path
        bpy.data.objects.remove(cam_obj, do_unlink=True)
        bpy.data.objects.remove(light_obj, do_unlink=True)
        bpy.data.cameras.remove(cam_data)
        bpy.data.lights.remove(light_data)

        result["rendered"] = len(result["thumbnails"]) > 0
        return result
    except Exception as e:
        result["error"] = str(e)
        return result

result = render_thumbnails(FILE_PATH, OUTPUT_DIR, BASENAME)
with open(OUTPUT_JSON, 'w', encoding='utf-8') as f:
    json.dump(result, f, indent=2)
print("THUMBNAIL_RESULT:" + json.dumps(result))
'''


def render_thumbnails(file_path: str, output_dir: str, basename: str,
                      timeout: int = 180) -> Dict:
    """
    使用 Blender 后台模式渲染四个角度的缩略图。

    渲染失败不会抛出异常，而是返回 error 信息。
    """
    if not os.path.isfile(BLENDER_EXE):
        return {
            "rendered": False,
            "error": f"Blender not found at: {BLENDER_EXE}",
            "thumbnails": {},
            "camera_profile": "four_view_ortho"
        }

    if not os.path.isfile(file_path):
        return {
            "rendered": False,
            "error": f"File not found: {file_path}",
            "thumbnails": {},
            "camera_profile": "four_view_ortho"
        }

    output_fd, output_json = tempfile.mkstemp(suffix='.json')
    os.close(output_fd)

    script_fd, script_path = tempfile.mkstemp(suffix='.py')
    os.close(script_fd)

    try:
        script_content = _build_thumbnail_script(
            file_path, output_dir, basename, output_json
        )
        with open(script_path, 'w', encoding='utf-8') as f:
            f.write(script_content)

        cmd = [BLENDER_EXE, "--background", "--python", script_path]

        result = subprocess.run(
            cmd, capture_output=True, timeout=timeout,
            encoding='utf-8', errors='replace'
        )

        thumb_result = None
        stdout_text = result.stdout or ""
        for line in stdout_text.split("\n"):
            if line.startswith("THUMBNAIL_RESULT:"):
                thumb_result = json.loads(line[len("THUMBNAIL_RESULT:"):])
                break

        if thumb_result is None and os.path.isfile(output_json):
            with open(output_json, 'r', encoding='utf-8') as f:
                content = f.read().strip()
                if content:
                    thumb_result = json.loads(content)

        if thumb_result is None:
            thumb_result = {
                "rendered": False,
                "error": f"Failed to get result. STDERR: {result.stderr[:500]}",
                "thumbnails": {},
                "camera_profile": "four_view_ortho"
            }

        return thumb_result

    except subprocess.TimeoutExpired:
        return {
            "rendered": False,
            "error": f"Thumbnail rendering timed out after {timeout}s",
            "thumbnails": {},
            "camera_profile": "four_view_ortho"
        }
    finally:
        for tmp_file in [output_json, script_path]:
            try:
                if os.path.isfile(tmp_file):
                    os.unlink(tmp_file)
            except Exception:
                pass
