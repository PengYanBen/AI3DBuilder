"""
扫描指定的 5 个代表性 glTF 模型，生成 Manifest JSON 和缩略图。
"""

import json
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from geometry_analyzer import analyze_asset, ANALYZER_VERSION, AnalyzerError
from thumbnail_renderer import render_thumbnails
from manifest_writer import (
    compute_sha256, create_manifest_record, generate_asset_id,
    save_manifest, validate_manifest_record
)
from path_policy import PathPolicy

PROJECT_DIR = r"D:\godotLearn\AI3DEnvironmentBuilder"
SOURCE_DIR = r"D:\godotLearn\AI3DEnvironmentBuilder\data\source\Downtown City MegaKit[Standard]\Exports\glTF (Godot)"
MANIFEST_DIR = os.path.join(PROJECT_DIR, "data", "manifests")
THUMBNAIL_DIR = os.path.join(PROJECT_DIR, "data", "thumbnails")

TARGET_FILES = [
    "Building_Medium_2_001.gltf",
    "Sidewalk_Planter.gltf",
    "Street_TIntersection.gltf",
    "Brick_Plain_1.gltf",
    "Prop_Bollard.gltf",
]


def main():
    os.makedirs(MANIFEST_DIR, exist_ok=True)
    os.makedirs(THUMBNAIL_DIR, exist_ok=True)

    path_policy = PathPolicy([SOURCE_DIR])

    results = []
    for filename in TARGET_FILES:
        file_path = os.path.join(SOURCE_DIR, filename)
        print(f"\n{'='*60}")
        print(f"扫描: {filename}")
        print(f"{'='*60}")

        if not os.path.isfile(file_path):
            print(f"  [错误] 文件不存在: {file_path}")
            results.append({"file": filename, "status": "error", "error": "File not found"})
            continue

        try:
            sha256 = compute_sha256(file_path)
            file_size = os.path.getsize(file_path)
            relative_path = path_policy.get_relative_path(file_path)
            library_id = path_policy.get_library_id(file_path)
            extension = ".gltf"
            asset_id = generate_asset_id(library_id, relative_path, sha256)

            print(f"  asset_id: {asset_id}")
            print(f"  sha256: {sha256[:16]}...")
            print(f"  file_size: {file_size} bytes")

            print(f"  [1/3] 几何分析...")
            analysis_result = analyze_asset(file_path, timeout=180)
            analysis_result["status"] = "succeeded"
            print(f"    mesh_count: {analysis_result.get('mesh_count', 0)}")
            print(f"    node_count: {analysis_result.get('node_count', 0)}")
            print(f"    materials: {len(analysis_result.get('materials', []))}")

            print(f"  [2/3] 缩略图渲染...")
            thumb_output_dir = os.path.join(THUMBNAIL_DIR, asset_id)
            thumbnail_result = render_thumbnails(file_path, thumb_output_dir, asset_id, timeout=180)
            if thumbnail_result.get("rendered", False):
                thumbs = thumbnail_result.get("thumbnails", {})
                print(f"    渲染成功: {list(thumbs.keys())}")
            else:
                print(f"    渲染失败: {thumbnail_result.get('error', 'unknown')}")

            print(f"  [3/3] 生成 Manifest...")
            record = create_manifest_record(
                library_id=library_id,
                relative_path=relative_path,
                extension=extension,
                sha256=sha256,
                file_size_bytes=file_size,
                analysis_result=analysis_result,
                thumbnail_result=thumbnail_result,
                godot_import_path=None,
                project_dir=PROJECT_DIR,
                settings_hash="",
            )

            validate_manifest_record(record)

            manifest_path = os.path.join(MANIFEST_DIR, f"{asset_id}.json")
            save_manifest(record, manifest_path)
            print(f"    Manifest 已保存: {manifest_path}")

            results.append({
                "file": filename,
                "status": "succeeded",
                "asset_id": asset_id,
                "manifest_path": manifest_path,
                "mesh_count": analysis_result.get("mesh_count", 0),
                "node_count": analysis_result.get("node_count", 0),
                "thumbnail_rendered": thumbnail_result.get("rendered", False),
            })

        except AnalyzerError as e:
            print(f"  [错误] 分析失败: {e}")
            results.append({"file": filename, "status": "error", "error": str(e)})
        except Exception as e:
            print(f"  [错误] 异常: {e}")
            traceback.print_exc()
            results.append({"file": filename, "status": "error", "error": str(e)})

    print(f"\n{'='*60}")
    print(f"扫描总结")
    print(f"{'='*60}")
    succeeded = sum(1 for r in results if r["status"] == "succeeded")
    failed = sum(1 for r in results if r["status"] == "error")
    print(f"  成功: {succeeded}/{len(results)}")
    print(f"  失败: {failed}/{len(results)}")
    for r in results:
        status_icon = "OK" if r["status"] == "succeeded" else "FAIL"
        print(f"  [{status_icon}] {r['file']}")
        if r["status"] == "succeeded":
            print(f"         asset_id: {r['asset_id']}")
            print(f"         mesh_count: {r['mesh_count']}, node_count: {r['node_count']}")
            print(f"         thumbnail: {'yes' if r['thumbnail_rendered'] else 'no'}")

    return results


if __name__ == "__main__":
    main()
