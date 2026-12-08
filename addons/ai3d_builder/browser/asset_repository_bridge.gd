@tool
class_name AssetRepositoryBridge
extends RefCounted

## Phase 2B — Asset Repository Bridge
## Phase 3 Task 7 — 扩展：分类业务数据通过 Python Service 异步获取
## GDScript 数据访问层，读取 SQLite 索引和 Manifest JSON 文件。
## 不创建第二个独立资产数据库，直接使用现有 data/manifests 和 data/asset_index.db。

const SERVICE_SCRIPT := "tools/python/classification_ui_service.py"
## REQUEST_TIMEOUT_MS 定义但无强制超时能力 — OS.execute() 是阻塞调用，无法在 GDScript 层实现超时
## 保留此常量用于文档参考，实际超时需在 Python 服务端实现
const REQUEST_TIMEOUT_MS := 30000

## Python 可执行文件路径 — 可通过 set_python_path() 配置，默认从环境变量或项目设置读取
var _python_path: String = ""

var _db_path: String = ""
var _manifest_dir: String = ""
var _thumbnail_dir: String = ""
var _project_root: String = ""
var _request_dir: String = ""
var _taxonomy_cache: Dictionary = {}
var _taxonomy_cache_time: int = 0

func _init(db_path: String = "", manifest_dir: String = "", thumbnail_dir: String = "") -> void:
    _project_root = ProjectSettings.globalize_path("res://")
    if db_path.is_empty():
        _db_path = ProjectSettings.globalize_path("res://data/asset_index.db")
    else:
        _db_path = db_path
    if manifest_dir.is_empty():
        _manifest_dir = ProjectSettings.globalize_path("res://data/manifests")
    else:
        _manifest_dir = manifest_dir
    if thumbnail_dir.is_empty():
        _thumbnail_dir = ProjectSettings.globalize_path("res://data/thumbnails")
    else:
        _thumbnail_dir = thumbnail_dir
    _request_dir = _project_root + "data/tmp/classification_requests"
    _ensure_request_dir()
    # 初始化 Python 路径：优先使用环境变量，回退到项目设置中的默认值
    _python_path = _detect_python_path()

func set_python_path(path: String) -> void:
    ## 配置 Python 可执行文件路径
    _python_path = path

func _detect_python_path() -> String:
    ## 检测 Python 可执行文件路径
    # 1. 优先使用环境变量 AI3D_PYTHON_PATH
    var env_path: String = OS.get_environment("AI3D_PYTHON_PATH")
    if not env_path.is_empty() and FileAccess.file_exists(env_path):
        return env_path
    # 2. 回退到项目设置
    var settings_path: String = ProjectSettings.get_setting(
        "ai3d_builder/python_path", ""
    )
    if not settings_path.is_empty() and FileAccess.file_exists(settings_path):
        return settings_path
    # 3. 最终回退：尝试常见路径
    var common_paths: Array[String] = [
        "C:/Users/11581/.local/bin/python3.14.exe",
        "python",
        "python3",
    ]
    for p in common_paths:
        if FileAccess.file_exists(p):
            return p
    # 如果都找不到，返回 "python" 让 OS.execute 尝试系统 PATH
    return "python"

# ============================================================================
# Database Initialization
# ============================================================================

func ensure_database() -> bool:
    ## 确保 SQLite 数据库存在并已初始化
    if not FileAccess.file_exists(_db_path):
        # 数据库不存在，需要通过 Python 工具初始化
        # 但我们可以从 manifest JSON 直接读取
        return false
    return true

# ============================================================================
# Asset Listing — 从 Manifest JSON 文件读取
# ============================================================================

func list_assets() -> Array[Dictionary]:
    ## 列出所有资产（从 manifest JSON 文件读取，不依赖 SQLite）
    var assets: Array[Dictionary] = []
    var dir := DirAccess.open(_manifest_dir)
    if dir == null:
        return assets

    dir.list_dir_begin()
    var file_name := dir.get_next()
    while file_name != "":
        if file_name.ends_with(".json"):
            var manifest_path := _manifest_dir + "/" + file_name
            var record := _load_manifest(manifest_path)
            if record.is_empty():
                file_name = dir.get_next()
                continue
            var summary := _extract_summary(record, manifest_path)
            assets.append(summary)
        file_name = dir.get_next()
    dir.list_dir_end()
    return assets

func list_assets_paginated(offset: int, limit: int) -> Array[Dictionary]:
    ## 分页列出资产（懒加载支持）
    var all := list_assets()
    var end_idx: int = min(offset + limit, all.size())
    if offset >= all.size():
        return []
    return all.slice(offset, end_idx)

func get_asset_count() -> int:
    ## 获取资产总数
    var count := 0
    var dir := DirAccess.open(_manifest_dir)
    if dir == null:
        return 0
    dir.list_dir_begin()
    var file_name := dir.get_next()
    while file_name != "":
        if file_name.ends_with(".json"):
            count += 1
        file_name = dir.get_next()
    dir.list_dir_end()
    return count

# ============================================================================
# Asset Detail — 从 Manifest JSON 读取完整数据
# ============================================================================

func get_asset_detail(asset_id: String) -> Dictionary:
    ## 获取资产完整详情（从 manifest JSON 读取）
    var manifest_path := _manifest_dir + "/" + asset_id + ".json"
    return _load_manifest(manifest_path)

# ============================================================================
# Thumbnail Paths
# ============================================================================

func get_thumbnail_paths(asset_id: String) -> Dictionary:
    ## 获取资产的缩略图路径
    var thumb_dir := _thumbnail_dir + "/" + asset_id
    var paths: Dictionary = {}

    var views: Array[String] = ["perspective", "front", "side", "top"]
    for view in views:
        var path: String = thumb_dir + "/" + asset_id + "_" + view + ".png"
        if FileAccess.file_exists(path):
            paths[view] = path
        else:
            paths[view] = ""
    return paths

# ============================================================================
# Search and Filter
# ============================================================================

func search_assets(filters: Dictionary) -> Array[Dictionary]:
    ## 搜索资产，支持多条件过滤
    var all := list_assets()
    var results: Array[Dictionary] = []

    for asset in all:
        if _matches_filters(asset, filters):
            results.append(asset)
    return results

func _matches_filters(asset: Dictionary, filters: Dictionary) -> bool:
    ## 检查资产是否匹配所有过滤条件
    if filters.has("category") and asset.get("category", "") != filters["category"]:
        return false
    if filters.has("subcategory") and asset.get("subcategory", "") != filters["subcategory"]:
        return false
    if filters.has("library_id") and asset.get("library_id", "") != filters["library_id"]:
        return false
    if filters.has("extension") and asset.get("extension", "") != filters["extension"]:
        return false
    if filters.has("status") and asset.get("status", "active") != filters["status"]:
        return false
    if filters.has("needs_review"):
        var needs_review_val: Variant = asset.get("needs_review", true)
        var needs_review: bool = bool(needs_review_val) if needs_review_val is bool else true
        if needs_review != filters["needs_review"]:
            return false
    if filters.has("name_search"):
        var search_text: String = filters["name_search"].to_lower()
        var asset_name: String = asset.get("relative_path", "").to_lower()
        if not asset_name.contains(search_text):
            return false
    if filters.has("min_mesh_count"):
        if asset.get("mesh_count", 0) < filters["min_mesh_count"]:
            return false
    if filters.has("max_mesh_count"):
        if asset.get("mesh_count", 0) > filters["max_mesh_count"]:
            return false
    return true

# ============================================================================
# Annotations
# ============================================================================

func get_annotations(asset_id: String) -> Dictionary:
    ## 获取资产标注（从 manifest JSON 读取）
    var detail := get_asset_detail(asset_id)
    return detail.get("annotations", {})

func set_annotation(asset_id: String, key: String, value: String, user: String = "editor") -> bool:
    ## 设置标注（写入 manifest JSON）
    ## 设计边界：
    ## - 只允许修改 annotations 字段，不能修改分类相关字段
    ## - Annotation 是轻量 key-value 元数据，不参与分类决策和审查流程
    ## - 与 Python Service 的并发写入风险：如果同时执行 submit_override，
    ##   可能发生丢失更新（最后写入者覆盖）。当前设计容忍此风险，
    ##   因为 annotation 和 classification 操作通常不会同时发生。
    ## - 如果未来 annotations 被纳入分类流程，需要通过 Python Service 统一管理
    var manifest_path := _manifest_dir + "/" + asset_id + ".json"
    var record := _load_manifest(manifest_path)
    if record.is_empty():
        return false

    if not record.has("annotations"):
        record["annotations"] = {}

    record["annotations"][key] = {
        "value": value,
        "set_by": user,
        "set_at": Time.get_datetime_string_from_system(false, true)
    }

    return _save_manifest(record, manifest_path)

func delete_annotation(asset_id: String, key: String) -> bool:
    ## 删除标注
    var manifest_path := _manifest_dir + "/" + asset_id + ".json"
    var record := _load_manifest(manifest_path)
    if record.is_empty():
        return false

    if record.has("annotations") and record["annotations"].has(key):
        record["annotations"].erase(key)
        return _save_manifest(record, manifest_path)
    return false

func update_classification(asset_id: String, category: String, subcategory: String, needs_review: bool) -> bool:
    ## @deprecated Phase 3 Task 7 — 分类修改必须通过 ClassificationEditor → submit_override_async() 进行
    ## 此方法直接修改 Manifest JSON，绕过分类历史记录，不再允许使用
    ## 保留仅为向后兼容，调用时输出警告并返回 false
    push_warning("update_classification() is deprecated. Use ClassificationEditor.submit_override_async() instead.")
    return false

# ============================================================================
# Version History
# ============================================================================

func get_version_history(asset_id: String) -> Array[Dictionary]:
    ## 获取版本历史（通过 asset_key 查找同一路径的所有版本）
    var detail := get_asset_detail(asset_id)
    if detail.is_empty():
        return []

    var library_id: String = detail.get("source", {}).get("library_id", "")
    var relative_path: String = detail.get("source", {}).get("relative_path", "")
    var asset_key := _generate_asset_key(library_id, relative_path)

    # 在所有 manifest 中查找具有相同 asset_key 的版本
    var versions: Array[Dictionary] = []
    var all := list_assets()
    for asset in all:
        if asset.get("asset_key", "") == asset_key:
            versions.append(asset)

    # 按版本号排序
    versions.sort_custom(func(a, b): return a.get("version_number", 0) < b.get("version_number", 0))
    return versions

# ============================================================================
# Categories and Libraries
# ============================================================================

func get_categories() -> Array[String]:
    ## 获取所有分类
    var categories: Array[String] = []
    var seen: Dictionary = {}
    var all := list_assets()
    for asset in all:
        var cat: String = asset.get("category", "unknown")
        if not seen.has(cat):
            seen[cat] = true
            categories.append(cat)
    categories.sort()
    return categories

func get_libraries() -> Array[String]:
    ## 获取所有库 ID
    var libraries: Array[String] = []
    var seen: Dictionary = {}
    var all := list_assets()
    for asset in all:
        var lib: String = asset.get("library_id", "")
        if not seen.has(lib):
            seen[lib] = true
            libraries.append(lib)
    libraries.sort()
    return libraries

# ============================================================================
# Internal Helpers
# ============================================================================

func _load_manifest(path: String) -> Dictionary:
    ## 加载 manifest JSON 文件
    if not FileAccess.file_exists(path):
        return {}
    var file := FileAccess.open(path, FileAccess.READ)
    if file == null:
        return {}
    var json_text := file.get_as_text()
    file.close()

    var json := JSON.new()
    var err := json.parse(json_text)
    if err != OK:
        return {}
    var data := json.data as Dictionary
    if data == null:
        return {}
    return data

func _save_manifest(record: Dictionary, path: String) -> bool:
    ## 保存 manifest JSON 文件（原子写入：先写 .tmp 再 rename）
    ## 原子写入防止部分写入导致 JSON 损坏
    var tmp_path := path + ".tmp"
    var file := FileAccess.open(tmp_path, FileAccess.WRITE)
    if file == null:
        return false
    var json_text := JSON.stringify(record, "  ")
    file.store_string(json_text)
    file.close()

    var err := DirAccess.rename_absolute(tmp_path, path)
    if err != OK:
        DirAccess.remove_absolute(tmp_path)
        return false
    return true

func _extract_summary(record: Dictionary, manifest_path: String) -> Dictionary:
    ## 从完整 manifest 记录提取搜索摘要
    var source: Dictionary = record.get("source", {})
    var analysis: Dictionary = record.get("analysis", {})
    var classification: Dictionary = record.get("classification", {})
    var review: Dictionary = record.get("review", {})
    var bounds: Dictionary = analysis.get("bounds", {})
    var thumbnail: Dictionary = analysis.get("thumbnail", {})
    var coord_frame: Dictionary = analysis.get("coordinate_frame", {})

    var library_id: String = source.get("library_id", "")
    var relative_path: String = source.get("relative_path", "")

    return {
        "asset_id": record.get("asset_id", ""),
        "asset_key": _generate_asset_key(library_id, relative_path),
        "library_id": library_id,
        "relative_path": relative_path,
        "extension": source.get("extension", ""),
        "sha256": source.get("sha256", ""),
        "file_size_bytes": source.get("file_size_bytes", 0),
        "status": _get_status_from_review(review),
        "scan_status": analysis.get("status", "pending"),
        "mesh_count": analysis.get("mesh_count", 0),
        "node_count": analysis.get("node_count", 0),
        "bounds_min": bounds.get("min", [0.0, 0.0, 0.0]),
        "bounds_max": bounds.get("max", [0.0, 0.0, 0.0]),
        "dimensions": bounds.get("dimensions", [0.0, 0.0, 0.0]),
        "material_count": analysis.get("materials", []).size(),
        "materials": analysis.get("materials", []),
        "has_transparent_material": _has_transparent_material(analysis),
        "has_texture": _has_texture(analysis),
        "source_up_axis": coord_frame.get("up_axis", ""),
        "source_forward_axis": coord_frame.get("forward_axis", ""),
        "thumbnail_path": thumbnail.get("project_relative_path", ""),
        "thumbnail_status": thumbnail.get("status", "unavailable"),
        "category": classification.get("category", "unknown"),
        "subcategory": classification.get("subcategory", "unknown"),
        "confidence": classification.get("confidence", 0.0),
        "needs_review": classification.get("needs_review", true),
        "review_status": review.get("status", "unreviewed"),
        "analyzer_version": analysis.get("analyzer_version", ""),
        "blender_version": analysis.get("blender_version", ""),
        "manifest_path": manifest_path,
        "nodes": analysis.get("nodes", []),
        "warnings": analysis.get("warnings", []),
        "annotations": record.get("annotations", {}),
    }

func _generate_asset_key(library_id: String, relative_path: String) -> String:
    ## 生成 asset_key（与 Python 端 generate_asset_key 一致）
    var raw := library_id + ":" + relative_path
    var hash_value := raw.sha256_text()
    return "key_" + hash_value.substr(0, 32)

func _get_status_from_review(review: Dictionary) -> String:
    ## 从 review.status 推导 asset 状态
    var status: String = review.get("status", "unreviewed")
    if status == "deleted":
        return "deleted"
    return "active"

func _has_transparent_material(analysis: Dictionary) -> bool:
    var materials: Array = analysis.get("materials", [])
    for mat in materials:
        if mat is Dictionary:
            if mat.get("alpha_mode", "OPAQUE") != "OPAQUE":
                return true
    return false

func _has_texture(analysis: Dictionary) -> bool:
    var materials: Array = analysis.get("materials", [])
    for mat in materials:
        if mat is Dictionary:
            if mat.get("texture_count", 0) > 0 or mat.get("has_texture", false):
                return true
    return false

# ============================================================================
# Phase 3 Task 7 — Classification Service (Async via Python Subprocess)
# ============================================================================

func _ensure_request_dir() -> void:
    ## 确保临时请求目录存在，并清理超过 24 小时的旧请求文件
    ## 失败请求文件保留用于诊断，但不会无限积累
    if not DirAccess.dir_exists_absolute(_request_dir):
        DirAccess.make_dir_recursive_absolute(_request_dir)
    else:
        _cleanup_stale_request_files()

func _cleanup_stale_request_files() -> void:
    ## 清理超过 24 小时的旧请求文件（包括 .json 和 .json.tmp）
    ## 失败请求文件保留用于诊断，但超过 24 小时的会被自动清理
    var now_unix := Time.get_unix_time_from_system()
    var stale_threshold := 86400  # 24 小时（秒）
    var dir := DirAccess.open(_request_dir)
    if dir == null:
        return
    dir.list_dir_begin()
    var file_name := dir.get_next()
    while file_name != "":
        # 只清理 req_ 开头的文件（避免误删其他文件）
        if file_name.begins_with("req_") and (file_name.ends_with(".json") or file_name.ends_with(".json.tmp")):
            var file_path := _request_dir + "/" + file_name
            var modified_time := FileAccess.get_modified_time(file_path)
            if modified_time > 0 and (now_unix - modified_time) > stale_threshold:
                DirAccess.remove_absolute(file_path)
        file_name = dir.get_next()
    dir.list_dir_end()

func _generate_request_id() -> String:
    ## 生成唯一 request_id
    ## 使用微秒时间戳 + 进程ID + 随机数组合，确保跨进程唯一性
    ## 格式: req_{unix_micro}_{pid}_{random_6digit}
    var unix_time := Time.get_unix_time_from_system()
    var usec := int((unix_time - floor(unix_time)) * 1000000)
    var pid := OS.get_process_id()
    var random := randi() % 1000000
    return "req_%d_%d_%06d" % [int(unix_time) * 1000000 + usec, pid, random]

func _write_request_file(request: Dictionary) -> String:
    ## 写入请求 JSON 文件，返回文件路径
    ## 使用原子写入（先写 .tmp 文件，再 rename）避免 TOCTOU 竞态
    ## 失败请求文件保留在 _request_dir 中，可用于诊断
    ## 清理策略：应用启动时清理超过 24 小时的旧请求文件
    var request_id: String = request.get("request_id", _generate_request_id())
    var file_path := _request_dir + "/" + request_id + ".json"
    # 如果文件已存在（极小概率），生成新的 request_id
    while FileAccess.file_exists(file_path):
        request_id = _generate_request_id()
        request["request_id"] = request_id
        file_path = _request_dir + "/" + request_id + ".json"

    # 原子写入：先写临时文件，再 rename
    var tmp_path := file_path + ".tmp"
    var file := FileAccess.open(tmp_path, FileAccess.WRITE)
    if file == null:
        push_error("Failed to write request file: " + tmp_path)
        return ""
    file.store_string(JSON.stringify(request))
    file.close()

    # rename 实现原子性（DirAccess.rename 在同一文件系统上是原子的）
    var err := DirAccess.rename_absolute(tmp_path, file_path)
    if err != OK:
        push_error("Failed to rename request file: " + tmp_path + " -> " + file_path)
        DirAccess.remove_absolute(tmp_path)
        return ""
    return file_path

func _execute_python_service(request_path: String) -> Dictionary:
    ## 在工作线程中执行 Python 子进程，返回解析后的 Response
    ## 注意：此方法应在 WorkerThreadPool 任务中调用，不要在主线程调用
    var service_script := _project_root + SERVICE_SCRIPT
    var args := [service_script, "--request-file", request_path,
                 "--project-root", _project_root]
    var output := []
    # 第四参数 false：不合并 stderr 到 stdout，确保 stdout 只包含协议 JSON
    var exit_code := OS.execute(_python_path, args, output, false)

    # 只有成功时才清理请求文件；失败时保留用于诊断
    if exit_code == 0:
        _cleanup_request_file(request_path)

    if exit_code != 0:
        return {
            "status": "error",
            "error_code": "INTERNAL_ERROR",
            "error_message": "Python service exited with code %d" % exit_code
        }

    if output.is_empty():
        return {
            "status": "error",
            "error_code": "INTERNAL_ERROR",
            "error_message": "No output from Python service"
        }

    var response_text: String = output[0]
    var json := JSON.new()
    var err := json.parse(response_text)
    if err != OK:
        return {
            "status": "error",
            "error_code": "PARSE_ERROR",
            "error_message": "Failed to parse Python service response"
        }

    var response := json.data as Dictionary
    if response == null:
        return {
            "status": "error",
            "error_code": "PARSE_ERROR",
            "error_message": "Python service response is not a Dictionary"
        }
    return response

func _cleanup_request_file(request_path: String) -> void:
    ## 清理临时请求文件
    if FileAccess.file_exists(request_path):
        DirAccess.remove_absolute(request_path)

func get_classification_detail_async(
    asset_id: String,
    callback: Callable
) -> void:
    ## 异步获取资产分类详情（当前分类 + 候选 + 决策 + 事件）
    ## callback 签名: callback(response: Dictionary) -> void
    var request_id := _generate_request_id()
    var request := {
        "request_id": request_id,
        "action": "get_classification_detail",
        "params": {"asset_id": asset_id}
    }
    var request_path := _write_request_file(request)
    if request_path.is_empty():
        callback.call({
            "status": "error",
            "error_code": "IO_ERROR",
            "error_message": "Failed to write request file"
        })
        return

    WorkerThreadPool.add_task(
        _python_service_task.bind(request_path, callback),
        false,
        "cls_detail_" + request_id
    )

func get_taxonomy_async(callback: Callable) -> void:
    ## 异步获取分类体系定义
    ## callback 签名: callback(response: Dictionary) -> void

    # 使用缓存（30 分钟有效期）
    var now := Time.get_ticks_msec()
    if _taxonomy_cache.size() > 0 and (now - _taxonomy_cache_time) < 1800000:
        # 缓存命中：使用 call_deferred 保持与未命中时一致的调度方式
        callback.call_deferred({
            "status": "ok",
            "data": _taxonomy_cache
        })
        return

    var request_id := _generate_request_id()
    var request := {
        "request_id": request_id,
        "action": "get_taxonomy",
        "params": {}
    }
    var request_path := _write_request_file(request)
    if request_path.is_empty():
        callback.call({
            "status": "error",
            "error_code": "IO_ERROR",
            "error_message": "Failed to write request file"
        })
        return

    WorkerThreadPool.add_task(
        _python_service_task.bind(request_path, callback, true),
        false,
        "cls_taxonomy_" + request_id
    )

func submit_override_async(
    asset_id: String,
    category: String,
    subcategory: String,
    role: String,
    facade_orientation: String,
    tags: Array,
    notes: String,
    expected_version: String,
    callback: Callable
) -> void:
    ## 异步提交人工分类覆盖
    ## callback 签名: callback(response: Dictionary) -> void
    var request_id := _generate_request_id()
    var request := {
        "request_id": request_id,
        "action": "submit_override",
        "params": {
            "asset_id": asset_id,
            "expected_version": expected_version,
            "category": category,
            "subcategory": subcategory,
            "role": role,
            "facade_orientation": facade_orientation,
            "tags": tags,
            "notes": notes,
        }
    }
    var request_path := _write_request_file(request)
    if request_path.is_empty():
        callback.call({
            "status": "error",
            "error_code": "IO_ERROR",
            "error_message": "Failed to write request file"
        })
        return

    WorkerThreadPool.add_task(
        _python_service_task.bind(request_path, callback),
        false,
        "cls_override_" + request_id
    )

func _python_service_task(
    request_path: String,
    callback: Callable,
    cache_taxonomy: bool = false
) -> void:
    ## WorkerThreadPool 任务：执行 Python 服务调用
    ## 注意：此方法在工作线程中执行，不能直接操作 UI
    var response := _execute_python_service(request_path)

    if cache_taxonomy and response.get("status", "") == "ok":
        _taxonomy_cache = response.get("data", {})
        _taxonomy_cache_time = Time.get_ticks_msec()

    # 通过 call_deferred 在主线程回调
    callback.call_deferred(response)
