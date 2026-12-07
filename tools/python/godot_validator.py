"""
P1.8 Godot Import Validation - 验证分析后的源资产能否被 Godot 4.7.2 实际导入

使用 Godot headless 模式验证导入。
"""

import json
import os
import subprocess
import tempfile
from typing import Dict, Optional


GODOT_EXE = os.environ.get(
    "GODOT_EXE",
    r"D:\Godot_v4.7.2-stable_win64.exe\Godot_v4.7.2-stable_win64_console.exe"
)


class GodotValidationError(Exception):
    """Godot 导入验证失败异常"""
    pass


def check_godot_available() -> bool:
    """检查 Godot 是否可用"""
    if not os.path.isfile(GODOT_EXE):
        return False
    try:
        result = subprocess.run(
            [GODOT_EXE, "--version"],
            capture_output=True, timeout=30,
            encoding='utf-8', errors='replace'
        )
        return "4.7" in result.stdout
    except Exception:
        return False


def validate_godot_import(
    file_path: str,
    project_dir: str,
    timeout: int = 120
) -> Dict:
    """
    验证模型文件能否被 Godot 4.7.2 导入。

    Args:
        file_path: 要验证的模型文件路径
        project_dir: Godot 项目目录
        timeout: 超时秒数

    Returns:
        包含验证结果的字典:
        {
            "valid": bool,
            "error": str or None,
            "godot_version": str,
            "imported_resource_path": str or None
        }
    """
    result = {
        "valid": False,
        "error": None,
        "godot_version": "",
        "imported_resource_path": None,
        "load_verified": False
    }

    if not os.path.isfile(GODOT_EXE):
        result["error"] = f"Godot not found at: {GODOT_EXE}"
        return result

    if not os.path.isfile(file_path):
        result["error"] = f"File not found: {file_path}"
        return result

    # 获取 Godot 版本
    try:
        version_result = subprocess.run(
            [GODOT_EXE, "--version"],
            capture_output=True, timeout=30,
            encoding='utf-8', errors='replace'
        )
        result["godot_version"] = version_result.stdout.strip()
    except Exception:
        result["godot_version"] = "unknown"

    # 将文件复制到项目的 source 目录进行导入测试
    ext = os.path.splitext(file_path)[1].lower()
    if ext not in [".glb", ".gltf"]:
        result["error"] = f"Unsupported extension for Godot import: {ext}"
        return result

    # 创建测试导入目录（不能在 data/source/ 下，因为该目录有 .gdignore）
    test_source_dir = os.path.join(project_dir, "tests", "_godot_import_test")
    os.makedirs(test_source_dir, exist_ok=True)

    test_filename = f"_test_import{ext}"
    test_file_path = os.path.join(test_source_dir, test_filename)

    # 复制文件到测试目录
    import shutil
    shutil.copy2(file_path, test_file_path)

    try:
        # 运行 Godot headless 导入
        cmd = [
            GODOT_EXE,
            "--headless",
            "--import",
        ]

        import_result = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            cwd=project_dir,
            encoding='utf-8',
            errors='replace'
        )

        # 检查导入是否成功
        # Godot 4.x 导入后：
        # 1. 源文件目录生成 .import 文件
        # 2. .godot/imported/ 目录生成实际资源文件
        import_file = test_file_path + ".import"

        # 检查 .import 文件
        import_file_exists = os.path.isfile(import_file)

        # 检查 .godot/imported/ 目录中是否有对应的导入资源
        imported_dir = os.path.join(project_dir, ".godot", "imported")
        imported_resource_exists = False
        if os.path.isdir(imported_dir):
            test_basename = os.path.splitext(test_filename)[0]
            for f in os.listdir(imported_dir):
                if f.startswith(test_basename):
                    imported_resource_exists = True
                    break

        # 也检查源目录中是否有额外文件（向后兼容 Godot 3.x）
        imported_files = []
        for f in os.listdir(test_source_dir):
            if f.startswith("_test_import") and f != test_filename:
                imported_files.append(f)

        if import_file_exists or imported_resource_exists or len(imported_files) > 0:
            result["valid"] = True
            # 推导 res:// 路径
            rel_path = os.path.relpath(test_file_path, project_dir)
            res_path = "res://" + rel_path.replace("\\", "/")
            result["imported_resource_path"] = res_path

            # D7: 验证资源可加载性 — 创建 GDScript 尝试 load()
            try:
                gd_script = (
                    "extends SceneTree\n"
                    "func _init():\n"
                    f'    var r = load("{res_path}")\n'
                    '    if r:\n'
                    f'        print("LOAD_SUCCESS:{res_path}")\n'
                    '    else:\n'
                    f'        print("LOAD_FAILED:{res_path}")\n'
                    "    quit()\n"
                )
                script_fd, script_path = tempfile.mkstemp(
                    suffix='.gd', dir=project_dir
                )
                with os.fdopen(script_fd, 'w', encoding='utf-8') as f:
                    f.write(gd_script)

                load_cmd = [
                    GODOT_EXE,
                    "--headless",
                    "--script",
                    os.path.basename(script_path),
                ]
                load_result = subprocess.run(
                    load_cmd,
                    capture_output=True,
                    timeout=timeout,
                    cwd=project_dir,
                    encoding='utf-8',
                    errors='replace'
                )
                load_stdout = load_result.stdout or ""
                if "LOAD_SUCCESS:" in load_stdout:
                    result["load_verified"] = True
                elif "LOAD_FAILED:" in load_stdout:
                    result["load_verified"] = False
                    result["error"] = "Resource exists but load() returned null"
                else:
                    result["load_verified"] = False
                    result["error"] = "Could not determine load status"
            except Exception as e:
                result["load_verified"] = False
                result["error"] = f"Load verification failed: {e}"
            finally:
                try:
                    if os.path.isfile(script_path):
                        os.unlink(script_path)
                except Exception:
                    pass
        else:
            # 检查 stderr 中是否有错误
            stderr_lines = import_result.stderr.strip().split("\n") if import_result.stderr else []
            error_lines = [l for l in stderr_lines if "ERROR" in l or "error" in l.lower()]
            if error_lines:
                result["error"] = "; ".join(error_lines[:3])
            else:
                result["error"] = "Import completed but no imported files detected"

    except subprocess.TimeoutExpired:
        result["error"] = f"Godot import timed out after {timeout}s"
    except Exception as e:
        result["error"] = str(e)
    finally:
        # 清理测试文件
        try:
            for f in os.listdir(test_source_dir):
                if f.startswith("_test_import"):
                    os.unlink(os.path.join(test_source_dir, f))
            if os.path.isdir(test_source_dir) and not os.listdir(test_source_dir):
                os.rmdir(test_source_dir)
        except Exception:
            pass

    return result
