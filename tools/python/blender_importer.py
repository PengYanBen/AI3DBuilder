"""
P1.2 Blender Importer - 通过 Blender 后台 Python 导入支持的模型

支持 GLB、GLTF 格式，其他格式根据 Blender 实际导入能力处理。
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

SUPPORTED_EXTENSIONS = {".glb", ".gltf"}


class BlenderImportError(Exception):
    """Blender 导入失败异常"""
    pass


class BlenderNotAvailableError(Exception):
    """Blender 不可用异常"""
    pass


def check_blender_available() -> bool:
    """检查 Blender 是否可用"""
    if not os.path.isfile(BLENDER_EXE):
        return False
    try:
        result = subprocess.run(
            [BLENDER_EXE, "--background", "--python-expr",
             "import bpy; print('OK')"],
            capture_output=True, text=True, timeout=30
        )
        return "OK" in result.stdout
    except Exception:
        return False


def _build_import_script(file_path: str, output_path: str) -> str:
    """构建嵌入参数的 Blender 脚本"""
    # 将路径直接嵌入脚本，避免 sys.argv 解析问题
    return f'''
import bpy
import json
import sys

FILE_PATH = r"{file_path}"
OUTPUT_PATH = r"{output_path}"

def import_and_analyze(filepath):
    result = {{
        "imported": False,
        "error": None,
        "objects": [],
        "mesh_count": 0,
        "node_count": 0,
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
        for obj in bpy.context.scene.objects:
            obj_info = {{
                "name": obj.name,
                "type": obj.type,
                "location": [obj.location.x, obj.location.y, obj.location.z],
                "rotation_euler": [obj.rotation_euler.x, obj.rotation_euler.y, obj.rotation_euler.z],
                "scale": [obj.scale.x, obj.scale.y, obj.scale.z],
            }}
            if obj.type == 'MESH':
                result["mesh_count"] += 1
                obj_info["vertex_count"] = len(obj.data.vertices)
                obj_info["face_count"] = len(obj.data.polygons)
                obj_info["material_count"] = len(obj.data.materials)
            result["objects"].append(obj_info)
        result["node_count"] = len(result["objects"])
        return result
    except Exception as e:
        result["error"] = str(e)
        return result

result = import_and_analyze(FILE_PATH)
with open(OUTPUT_PATH, 'w', encoding='utf-8') as f:
    json.dump(result, f, indent=2)
print("IMPORT_RESULT:" + json.dumps(result))
'''


def import_model(file_path: str, timeout: int = 120) -> Dict:
    """
    使用 Blender 后台模式导入模型文件。

    Args:
        file_path: 模型文件路径
        timeout: 超时秒数

    Returns:
        包含导入结果和基本信息的字典

    Raises:
        BlenderNotAvailableError: Blender 不可用
        BlenderImportError: 导入失败
    """
    if not os.path.isfile(BLENDER_EXE):
        raise BlenderNotAvailableError(f"Blender not found at: {BLENDER_EXE}")

    if not os.path.isfile(file_path):
        raise BlenderImportError(f"File not found: {file_path}")

    ext = os.path.splitext(file_path)[1].lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise BlenderImportError(f"Unsupported extension: {ext}")

    # 创建临时输出文件和脚本文件
    output_fd, output_path = tempfile.mkstemp(suffix='.json')
    os.close(output_fd)

    script_fd, script_path = tempfile.mkstemp(suffix='.py')
    os.close(script_fd)

    try:
        # 写入嵌入参数的脚本
        script_content = _build_import_script(file_path, output_path)
        with open(script_path, 'w', encoding='utf-8') as f:
            f.write(script_content)

        cmd = [
            BLENDER_EXE,
            "--background",
            "--python", script_path,
        ]

        result = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            encoding='utf-8',
            errors='replace'
        )

        # 从 stdout 中查找结果行（优先）
        import_result = None
        stdout_text = result.stdout or ""
        for line in stdout_text.split("\n"):
            if line.startswith("IMPORT_RESULT:"):
                import_result = json.loads(line[len("IMPORT_RESULT:"):])
                break

        # 如果 stdout 没有，尝试从文件读取
        if import_result is None and os.path.isfile(output_path):
            with open(output_path, 'r', encoding='utf-8') as f:
                content = f.read().strip()
                if content:
                    import_result = json.loads(content)

        if import_result is None:
            import_result = {
                "imported": False,
                "error": f"No result. STDOUT: {result.stdout[:300]}, "
                         f"STDERR: {result.stderr[:300]}"
            }

        if not import_result.get("imported", False):
            error_msg = import_result.get("error", "Unknown import error")
            raise BlenderImportError(error_msg)

        return import_result

    except subprocess.TimeoutExpired:
        raise BlenderImportError(f"Blender import timed out after {timeout}s")
    finally:
        for tmp_file in [output_path, script_path]:
            try:
                if os.path.isfile(tmp_file):
                    os.unlink(tmp_file)
            except Exception:
                pass
