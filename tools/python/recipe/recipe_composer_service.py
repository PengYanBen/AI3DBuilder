"""
Phase 5 — Recipe Composer Service

Godot 插件调用的 Python 服务，执行 Recipe 组合并返回结果。
通过 JSON 文件接口与 Godot 通信（与 classification_ui_service.py 模式一致）。

用法：
    python recipe_composer_service.py --request-file <path> --project-root <path>

请求 JSON 格式：
    {"request_id": "...", "action": "compose", "params": {"recipe_id": "..."}}

响应 JSON 格式（stdout）：
    {"status": "ok", "data": {...composition_result...}}
    {"status": "error", "error_code": "...", "error_message": "..."}
"""

import os
import sys
import json
import argparse

# 将 tools/python 加入 sys.path
_script_dir = os.path.dirname(os.path.abspath(__file__))
_tools_python_dir = os.path.dirname(_script_dir)
if _tools_python_dir not in sys.path:
    sys.path.insert(0, _tools_python_dir)

from recipe.composer import SceneComposer
from recipe.repository import RecipeRepository
from manifest_repository import ManifestRepository


def handle_compose(params: dict, project_root: str) -> dict:
    """执行 Recipe 组合"""
    recipe_id = params.get("recipe_id", "")
    if not recipe_id:
        return {
            "status": "error",
            "error_code": "MISSING_PARAM",
            "error_message": "recipe_id is required",
        }

    # 数据路径
    recipe_dir = os.path.join(project_root, "data", "recipes")
    manifest_dir = os.path.join(project_root, "data", "manifests")
    db_path = os.path.join(project_root, "data", "asset_index.db")

    # 初始化 repositories
    recipe_repo = RecipeRepository(recipe_dir, db_path)
    recipe_repo.init()

    manifest_repo = ManifestRepository(manifest_dir, db_path)
    manifest_repo.init()

    # 执行组合
    composer = SceneComposer(recipe_repo, manifest_repo)
    try:
        result = composer.compose(recipe_id)
        return {
            "status": "ok",
            "data": result.to_dict(),
        }
    except Exception as e:
        return {
            "status": "error",
            "error_code": "COMPOSITION_ERROR",
            "error_message": str(e),
        }


def handle_list_recipes(params: dict, project_root: str) -> dict:
    """列出所有可用 Recipe"""
    recipe_dir = os.path.join(project_root, "data", "recipes")
    if not os.path.isdir(recipe_dir):
        return {"status": "ok", "data": {"recipes": []}}

    recipes = []
    for fname in os.listdir(recipe_dir):
        if not fname.endswith(".json"):
            continue
        fpath = os.path.join(recipe_dir, fname)
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                data = json.load(f)
            recipes.append({
                "recipe_id": data.get("recipe_id", ""),
                "display_name": data.get("display_name", ""),
                "category": data.get("category", ""),
                "module_count": len(data.get("modules", [])),
                "file_name": fname,
            })
        except (json.JSONDecodeError, OSError):
            continue

    return {"status": "ok", "data": {"recipes": recipes}}


def main():
    parser = argparse.ArgumentParser(description="Recipe Composer Service")
    parser.add_argument("--request-file", required=True, help="Request JSON file path")
    parser.add_argument("--project-root", required=True, help="Project root directory")
    args = parser.parse_args()

    # 读取请求
    if not os.path.isfile(args.request_file):
        print(json.dumps({
            "status": "error",
            "error_code": "IO_ERROR",
            "error_message": "Request file not found",
        }))
        return

    with open(args.request_file, "r", encoding="utf-8") as f:
        request = json.load(f)

    action = request.get("action", "")
    params = request.get("params", {})

    # 分发
    if action == "compose":
        response = handle_compose(params, args.project_root)
    elif action == "list_recipes":
        response = handle_list_recipes(params, args.project_root)
    else:
        response = {
            "status": "error",
            "error_code": "UNKNOWN_ACTION",
            "error_message": f"Unknown action: {action}",
        }

    # 输出响应到 stdout
    print(json.dumps(response))


if __name__ == "__main__":
    main()
