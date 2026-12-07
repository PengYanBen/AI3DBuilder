"""
Asset Scanner - 主扫描调度器

协调 PathPolicy、BlenderImporter、GeometryAnalyzer、ThumbnailRenderer、
ManifestWriter、IncrementalScanner、GodotValidator、ScanReport 完成完整扫描流程。
"""

import hashlib
import json
import os
import pathlib
import sys
from datetime import datetime, timezone
from typing import Dict, List, Optional

# 将 tools/python 目录添加到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from path_policy import PathPolicy, PathPolicyError, SUPPORTED_EXTENSIONS
from blender_importer import BlenderImportError, check_blender_available
from geometry_analyzer import AnalyzerError, analyze_asset, ANALYZER_VERSION
from thumbnail_renderer import render_thumbnails
from manifest_writer import (
    compute_sha256, create_manifest_record, generate_asset_id,
    save_manifest, validate_manifest_record, ManifestError
)
from incremental_scanner import IncrementalScanner
from godot_validator import validate_godot_import, check_godot_available
from scan_report import ScanReport
from database import generate_asset_key
from manifest_repository import ManifestRepository


class AssetScanner:
    """主扫描调度器"""

    def __init__(
        self,
        allowed_roots: List[str],
        project_dir: str,
        manifest_dir: str = None,
        thumbnail_dir: str = None,
        report_dir: str = None,
        extensions: set = None,
        enable_thumbnails: bool = True,
        enable_godot_validation: bool = True,
        db_path: str = None,
    ):
        self.path_policy = PathPolicy(allowed_roots)
        self.project_dir = project_dir
        self.manifest_dir = manifest_dir or os.path.join(project_dir, "data", "manifests")
        self.thumbnail_dir = thumbnail_dir or os.path.join(project_dir, "data", "thumbnails")
        self.report_dir = report_dir or os.path.join(project_dir, "data", "reports")
        self.extensions = extensions or SUPPORTED_EXTENSIONS
        self.enable_thumbnails = enable_thumbnails
        self.enable_godot_validation = enable_godot_validation
        self.incremental_scanner = IncrementalScanner(self.manifest_dir)
        self.report = ScanReport()

        # Phase 2A: Manifest Repository (SQLite 索引)
        self.db_path = db_path or os.path.join(project_dir, "data", "asset_index.db")
        self.repository = ManifestRepository(self.manifest_dir, self.db_path)
        self.repository.init()

        # 获取 Blender 版本
        self.blender_version = self._get_blender_version()
        self.settings_hash = self._compute_settings_hash()

    def _compute_settings_hash(self) -> str:
        """D9: 计算分析设置的哈希值，用于检测设置变更"""
        settings = {
            "enable_thumbnails": self.enable_thumbnails,
            "enable_godot_validation": self.enable_godot_validation,
            "extensions": sorted(list(self.extensions)),
        }
        raw = json.dumps(settings, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _get_blender_version(self) -> str:
        """获取 Blender 版本字符串"""
        if check_blender_available():
            from blender_importer import BLENDER_EXE
            import subprocess
            try:
                result = subprocess.run(
                    [BLENDER_EXE, "--version"],
                    capture_output=True, text=True, timeout=30
                )
                first_line = result.stdout.strip().split("\n")[0]
                return first_line
            except Exception:
                return "unknown"
        return "unavailable"

    def scan(self) -> Dict:
        """
        执行完整扫描流程。

        Returns:
            扫描报告字典
        """
        self.report = ScanReport()
        all_files = []
        scanned_asset_ids = set()

        # Phase 2A: 记录扫描开始
        scan_id = self.repository.scan_status.start_scan()

        # 1. 递归扫描所有支持的文件
        for root in self.path_policy.allowed_roots:
            try:
                files = self.path_policy.scan_directory(str(root), self.extensions)
                all_files.extend(files)
            except PathPolicyError as e:
                self.report.add_skip(str(root), f"Path policy error: {e}")

        # 2. 逐个处理文件
        for file_path in all_files:
            asset_id = self._process_file(file_path)
            if asset_id:
                scanned_asset_ids.add(asset_id)

        # 3. D10: 清理孤立的 manifest 文件（源文件已删除）
        orphaned = self.incremental_scanner.cleanup_orphaned_manifests(scanned_asset_ids)
        for path in orphaned:
            self.report.add_skip(path, "Orphaned manifest removed (source file deleted)")

        # 4. Phase 2A: 同步所有 manifest 到 SQLite 索引
        sync_result = self.repository.sync.sync_all_manifests()

        # 5. Phase 2A: 检测并处理丢失的 manifest（DB 中有但 JSON 不存在）
        missing = self.repository.sync.detect_missing_manifests()
        if missing:
            self.repository.sync.mark_deleted_in_db(missing)

        # 6. 完成报告
        self.report.complete()

        # 7. 保存报告
        report_path = os.path.join(
            self.report_dir,
            f"scan_report_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.json"
        )
        self.report.save(report_path)

        # 8. Phase 2A: 记录扫描完成
        stats = self.report.to_dict()["summary"]
        self.repository.scan_status.complete_scan(scan_id, {
            "total_files": stats["total_scanned"],
            "succeeded": stats["succeeded"],
            "failed": stats["failed"],
            "reused": stats["reused"],
            "skipped": stats["skipped"],
            "orphaned_cleaned": len(orphaned),
            "report_path": report_path,
        })

        return self.report.to_dict()

    def _process_file(self, file_path: str) -> Optional[str]:
        """处理单个文件，返回 asset_id 或 None"""
        try:
            # 安全路径检查
            if not self.path_policy.is_path_safe(file_path):
                self.report.add_skip(file_path, "Path outside allowed roots")
                return None

            # 计算相对路径和库 ID
            relative_path = self.path_policy.get_relative_path(file_path)
            library_id = self.path_policy.get_library_id(file_path)
            extension = pathlib.Path(file_path).suffix.lower()

            # 检查扩展名支持
            if extension not in self.extensions:
                self.report.add_skip(
                    file_path, f"Unsupported extension: {extension}"
                )
                return None

            # 计算 SHA-256
            sha256 = compute_sha256(file_path)
            file_size = os.path.getsize(file_path)

            # 生成 asset_id
            asset_id = generate_asset_id(library_id, relative_path, sha256)

            # 增量扫描检查
            needs_reanalysis, reason = self.incremental_scanner.needs_reanalysis(
                asset_id, sha256, ANALYZER_VERSION, self.blender_version,
                self.settings_hash
            )

            if not needs_reanalysis:
                self.report.add_reuse(asset_id, relative_path, reason)
                return asset_id

            # 执行几何和材质分析
            try:
                analysis_result = analyze_asset(file_path)
                analysis_result["status"] = "succeeded"
            except AnalyzerError as e:
                self.report.add_failure(
                    relative_path, f"Analysis failed: {e}",
                    {"sha256": sha256, "asset_id": asset_id}
                )
                return None

            # 渲染缩略图（失败不影响分析）
            thumbnail_result = None
            if self.enable_thumbnails:
                basename = asset_id
                thumb_output_dir = os.path.join(self.thumbnail_dir, basename)
                thumbnail_result = render_thumbnails(
                    file_path, thumb_output_dir, basename
                )

            # Godot 导入验证
            godot_import_path = None
            if self.enable_godot_validation:
                godot_result = validate_godot_import(file_path, self.project_dir)
                if godot_result.get("valid", False):
                    godot_import_path = godot_result.get("imported_resource_path")
                analysis_result["godot_version"] = godot_result.get("godot_version", "")

            # 添加 Blender 版本
            analysis_result["blender_version"] = self.blender_version

            # 创建 manifest 记录
            record = create_manifest_record(
                library_id=library_id,
                relative_path=relative_path,
                extension=extension,
                sha256=sha256,
                file_size_bytes=file_size,
                analysis_result=analysis_result,
                thumbnail_result=thumbnail_result,
                godot_import_path=godot_import_path,
                project_dir=self.project_dir,
                settings_hash=self.settings_hash,
            )

            # 分类保护：重新分析时保留已有非默认分类和人工标注
            existing_manifest = self.incremental_scanner.load_existing_manifest(asset_id)
            if existing_manifest:
                existing_cls = existing_manifest.get("classification", {})
                existing_provenance = existing_cls.get("provenance", "unknown")
                # 已有分类不是默认的 unknown 时，保留分类（人工分类不被自动覆盖）
                if existing_provenance != "unknown":
                    record["classification"] = existing_cls
                # 保留人工标注
                if existing_manifest.get("annotations"):
                    record["annotations"] = existing_manifest["annotations"]
                # 保留审查状态（已审查的不重置为 unreviewed）
                existing_review = existing_manifest.get("review", {})
                if existing_review.get("status", "unreviewed") != "unreviewed":
                    record["review"] = existing_review

            # 验证 manifest
            try:
                validate_manifest_record(record)
            except ManifestError as e:
                self.report.add_failure(
                    relative_path, f"Manifest validation failed: {e}",
                    {"sha256": sha256, "asset_id": asset_id}
                )
                return None

            # 保存 manifest
            manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
            save_manifest(record, manifest_path)

            # 更新增量扫描缓存
            self.incremental_scanner.save_manifest(record)

            # Phase 2A: 同步到 SQLite 索引
            self.repository.crud._upsert_db_entry(record, manifest_path)

            # Phase 2A: 记录版本信息
            asset_key = generate_asset_key(library_id, relative_path)
            # 检查是否有前驱版本（同 asset_key 但不同 asset_id）
            existing_versions = self.repository.versions.get_version_chain(asset_key)
            supersedes = None
            for v in existing_versions:
                if v["asset_id"] != asset_id and v.get("supersedes") is None:
                    # 找到最近一个未被取代的版本
                    pass
            # 如果有旧版本，记录 supersedes 关系
            if existing_versions:
                last_version = existing_versions[-1]
                if last_version["asset_id"] != asset_id:
                    supersedes = last_version["asset_id"]
            self.repository.versions.record_version(
                asset_id, asset_key, sha256, supersedes=supersedes
            )

            self.report.add_success(
                asset_id, relative_path,
                {
                    "sha256": sha256[:16] + "...",
                    "mesh_count": analysis_result.get("mesh_count", 0),
                    "node_count": analysis_result.get("node_count", 0),
                    "thumbnail_rendered": thumbnail_result is not None and
                    thumbnail_result.get("rendered", False) if thumbnail_result else False,
                    "godot_valid": godot_import_path is not None,
                    "manifest_path": manifest_path,
                }
            )
            return asset_id

        except Exception as e:
            self.report.add_failure(file_path, f"Unexpected error: {e}")
            return None


def main():
    """命令行入口"""
    import argparse

    parser = argparse.ArgumentParser(
        description="AI 3D Environment Builder - Asset Scanner"
    )
    parser.add_argument(
        "--source-root", required=True,
        help="Source root directory to scan"
    )
    parser.add_argument(
        "--project-dir", required=True,
        help="Godot project directory"
    )
    parser.add_argument(
        "--no-thumbnails", action="store_true",
        help="Disable thumbnail rendering"
    )
    parser.add_argument(
        "--no-godot-validation", action="store_true",
        help="Disable Godot import validation"
    )

    args = parser.parse_args()

    scanner = AssetScanner(
        allowed_roots=[args.source_root],
        project_dir=args.project_dir,
        enable_thumbnails=not args.no_thumbnails,
        enable_godot_validation=not args.no_godot_validation,
    )

    report = scanner.scan()
    print(scanner.report.print_summary())
    return report


if __name__ == "__main__":
    main()
