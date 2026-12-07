"""
P1.9 Scan Report - 生成结构化扫描报告

包括成功、失败、跳过、重用数量及错误原因。
"""

import json
import os
from datetime import datetime, timezone
from typing import Dict, List


class ScanReport:
    """结构化扫描报告生成器"""

    def __init__(self):
        self.scanned: List[Dict] = []
        self.succeeded: List[Dict] = []
        self.failed: List[Dict] = []
        self.skipped: List[Dict] = []
        self.reused: List[Dict] = []
        self.started_at = datetime.now(timezone.utc)
        self.completed_at: datetime = None

    def add_success(self, asset_id: str, relative_path: str, details: Dict = None):
        """记录成功项"""
        entry = {
            "asset_id": asset_id,
            "relative_path": relative_path,
            "details": details or {}
        }
        self.succeeded.append(entry)
        self.scanned.append(entry)

    def add_failure(self, relative_path: str, error: str, details: Dict = None):
        """记录失败项"""
        entry = {
            "relative_path": relative_path,
            "error": error,
            "details": details or {}
        }
        self.failed.append(entry)
        self.scanned.append(entry)

    def add_skip(self, relative_path: str, reason: str, details: Dict = None):
        """记录跳过项"""
        entry = {
            "relative_path": relative_path,
            "reason": reason,
            "details": details or {}
        }
        self.skipped.append(entry)

    def add_reuse(self, asset_id: str, relative_path: str, reason: str,
                  details: Dict = None):
        """记录重用项"""
        entry = {
            "asset_id": asset_id,
            "relative_path": relative_path,
            "reason": reason,
            "details": details or {}
        }
        self.reused.append(entry)
        self.scanned.append(entry)

    def complete(self):
        """标记扫描完成"""
        self.completed_at = datetime.now(timezone.utc)

    def to_dict(self) -> Dict:
        """转换为字典"""
        return {
            "scan_report_version": "1.0",
            "started_at": self.started_at.isoformat(),
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "summary": {
                "total_scanned": len(self.scanned),
                "succeeded": len(self.succeeded),
                "failed": len(self.failed),
                "skipped": len(self.skipped),
                "reused": len(self.reused),
            },
            "succeeded": self.succeeded,
            "failed": self.failed,
            "skipped": self.skipped,
            "reused": self.reused,
        }

    def save(self, output_path: str) -> str:
        """保存报告到 JSON 文件"""
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)
        return output_path

    def print_summary(self) -> str:
        """打印摘要文本"""
        d = self.to_dict()
        s = d["summary"]
        lines = [
            "=== Scan Report ===",
            f"Started:  {d['started_at']}",
            f"Completed: {d['completed_at'] or '(in progress)'}",
            "",
            f"Total scanned: {s['total_scanned']}",
            f"  Succeeded: {s['succeeded']}",
            f"  Failed:   {s['failed']}",
            f"  Skipped:  {s['skipped']}",
            f"  Reused:   {s['reused']}",
        ]

        if self.failed:
            lines.append("")
            lines.append("Failures:")
            for item in self.failed:
                lines.append(f"  - {item['relative_path']}: {item['error']}")

        if self.skipped:
            lines.append("")
            lines.append("Skipped:")
            for item in self.skipped:
                lines.append(f"  - {item['relative_path']}: {item['reason']}")

        return "\n".join(lines)
