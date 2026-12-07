"""
P1.7 Incremental Scanner - 使用 SHA-256、Blender 版本、Analyzer 版本判断是否需要重新分析

增量扫描逻辑：
1. 计算文件 SHA-256
2. 检查现有 manifest 中的 SHA-256、analyzer_version、blender_version
3. 如果三者都相同，则跳过重新分析，复用现有结果
4. 如果任何一项不同，则重新分析
"""

import json
import os
from typing import Dict, List, Optional, Tuple


ANALYZER_VERSION = "1.0.0"


class IncrementalScanner:
    """增量扫描管理器"""

    def __init__(self, manifest_dir: str):
        self.manifest_dir = manifest_dir
        self._cache: Dict[str, Dict] = {}  # asset_id -> manifest record

    def _get_manifest_path(self, asset_id: str) -> str:
        """获取 manifest 文件路径"""
        return os.path.join(self.manifest_dir, f"{asset_id}.json")

    def load_existing_manifest(self, asset_id: str) -> Optional[Dict]:
        """加载现有的 manifest 记录"""
        if asset_id in self._cache:
            return self._cache[asset_id]

        manifest_path = self._get_manifest_path(asset_id)
        if os.path.isfile(manifest_path):
            try:
                with open(manifest_path, "r", encoding="utf-8") as f:
                    record = json.load(f)
                self._cache[asset_id] = record
                return record
            except (json.JSONDecodeError, IOError):
                return None
        return None

    def needs_reanalysis(
        self,
        asset_id: str,
        current_sha256: str,
        current_analyzer_version: str,
        current_blender_version: str,
        current_settings_hash: str = "",
    ) -> Tuple[bool, str]:
        """
        判断是否需要重新分析。

        Returns:
            (needs_reanalysis, reason)
            needs_reanalysis: True 表示需要重新分析
            reason: 说明原因
        """
        existing = self.load_existing_manifest(asset_id)

        if existing is None:
            return True, "No existing manifest"

        # 检查 SHA-256
        existing_sha = existing.get("source", {}).get("sha256", "")
        if existing_sha != current_sha256:
            return True, f"SHA-256 changed: {existing_sha[:16]}... -> {current_sha256[:16]}..."

        # 检查 analyzer_version
        existing_analyzer = existing.get("analysis", {}).get("analyzer_version", "")
        if existing_analyzer != current_analyzer_version:
            return True, f"Analyzer version changed: {existing_analyzer} -> {current_analyzer_version}"

        # 检查 blender_version
        existing_blender = existing.get("analysis", {}).get("blender_version", "")
        if existing_blender != current_blender_version:
            return True, f"Blender version changed: {existing_blender} -> {current_blender_version}"

        # D9: 检查分析设置变更
        if current_settings_hash:
            existing_settings = existing.get("analysis", {}).get("settings_hash", "")
            if existing_settings != current_settings_hash:
                return True, f"Analysis settings changed: {existing_settings} -> {current_settings_hash}"

        return False, "All versions match, reusing existing analysis"

    def save_manifest(self, record: Dict) -> str:
        """保存 manifest 记录"""
        asset_id = record["asset_id"]
        manifest_path = self._get_manifest_path(asset_id)
        os.makedirs(self.manifest_dir, exist_ok=True)
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(record, f, indent=2, ensure_ascii=False)
        self._cache[asset_id] = record
        return manifest_path

    def get_reuse_stats(self) -> Dict[str, int]:
        """获取复用统计"""
        return {
            "cached_records": len(self._cache),
        }

    def clear_cache(self) -> None:
        """清除内存缓存"""
        self._cache.clear()

    def cleanup_orphaned_manifests(self, current_asset_ids: set) -> List[str]:
        """
        D10: 清理孤立的 manifest 文件。
        
        当源文件被删除时，其 manifest 应该被清理。
        
        Args:
            current_asset_ids: 当前扫描中发现的所有 asset_id 集合
            
        Returns:
            被删除的 manifest 文件路径列表
        """
        deleted = []
        if not os.path.isdir(self.manifest_dir):
            return deleted
        
        for filename in os.listdir(self.manifest_dir):
            if not filename.endswith(".json"):
                continue
            asset_id = filename[:-5]  # 去掉 .json 后缀
            if asset_id not in current_asset_ids:
                manifest_path = os.path.join(self.manifest_dir, filename)
                try:
                    os.remove(manifest_path)
                    deleted.append(manifest_path)
                    # 同时清理内存缓存
                    if asset_id in self._cache:
                        del self._cache[asset_id]
                except OSError:
                    pass
        return deleted
