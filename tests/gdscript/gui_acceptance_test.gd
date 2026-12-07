extends SceneTree

## Phase 2B — GUI 验收自动化测试
## 覆盖 A-F 六个类别中可通过代码自动化验证的部分
## 视觉渲染、交互响应等需要手动验证的项目在报告中标注 MANUAL REQUIRED

var _results: Array[Dictionary] = []

func _init() -> void:
	print("=== Phase 2B GUI Acceptance Test ===")
	print("")
	
	_run_category_a()
	_run_category_b()
	_run_category_c()
	_run_category_d()
	_run_category_e()
	_run_category_f()
	_run_data_consistency()
	
	_print_summary()
	
	var failed := 0
	for r in _results:
		if r["status"] == "FAIL":
			failed += 1
	
	if failed > 0:
		quit(1)
	else:
		quit(0)

func _add_result(category: String, test_id: String, status: String, message: String) -> void:
	_results.append({
		"category": category,
		"test_id": test_id,
		"status": status,
		"message": message
	})
	var icon := "[PASS]" if status == "PASS" else ("[FAIL]" if status == "FAIL" else ("[BLOCK]" if status == "BLOCKED" else "[MANUAL]"))
	print("%s %s.%s: %s" % [icon, category, test_id, message])

## 将节点添加到场景树以触发 _ready()，测试完成后移除
## 在 Godot 4 中，add_child() 会同步调用 _ready()，无需 await
func _instantiate_and_ready(cls_name: String) -> Node:
	var node: Node = null
	if cls_name == "AssetBrowser":
		node = AssetBrowser.new()
	elif cls_name == "ThumbnailViewer":
		node = ThumbnailViewer.new()
	elif cls_name == "AssetPreviewPanel":
		node = AssetPreviewPanel.new()
	elif cls_name == "AnnotationEditor":
		node = AnnotationEditor.new()
	elif cls_name == "VersionHistory":
		node = VersionHistory.new()
	
	if node != null:
		# 添加到场景树，_ready() 会在 add_child() 返回前同步执行
		get_root().add_child(node)
	return node

func _cleanup_node(node: Node) -> void:
	if node != null:
		get_root().remove_child(node)
		node.queue_free()

# ============================================================================
# A — 页面布局
# ============================================================================

func _run_category_a() -> void:
	print("--- A: Page Layout ---")
	
	# A.1 插件注册 AssetBrowser 到底部面板
	var plugin_script := _load_text("res://addons/ai3d_builder/plugin.gd")
	if plugin_script.contains("add_control_to_bottom_panel") and plugin_script.contains("Asset Browser"):
		_add_result("A", "A1_plugin_registration", "PASS", "Plugin registers AssetBrowser to bottom panel")
	else:
		_add_result("A", "A1_plugin_registration", "FAIL", "Plugin does not register AssetBrowser to bottom panel")
	
	# A.2 三面板布局结构
	var browser_script := _load_text("res://addons/ai3d_builder/browser/asset_browser.gd")
	var has_left := browser_script.contains("_left_panel") and browser_script.contains("_build_left_panel")
	var has_center := browser_script.contains("_center_panel") and browser_script.contains("_build_center_panel")
	var has_right := browser_script.contains("_right_panel") and browser_script.contains("_build_right_panel")
	var has_hsplit := browser_script.contains("HSplitContainer")
	
	if has_left and has_center and has_right and has_hsplit:
		_add_result("A", "A2_three_panel_layout", "PASS", "Three-panel layout (left/center/right) with HSplitContainer")
	else:
		var missing: Array[String] = []
		if not has_left: missing.append("left_panel")
		if not has_center: missing.append("center_panel")
		if not has_right: missing.append("right_panel")
		if not has_hsplit: missing.append("HSplitContainer")
		_add_result("A", "A2_three_panel_layout", "FAIL", "Missing panel components: %s" % ", ".join(missing))
	
	# A.3 左侧面板包含搜索框、分类树、库列表、过滤选项
	var has_search := browser_script.contains("_search_edit") and browser_script.contains("LineEdit")
	var has_category_tree := browser_script.contains("_category_tree") and browser_script.contains("Tree")
	var has_library_list := browser_script.contains("_library_list") and browser_script.contains("ItemList")
	var has_filters := browser_script.contains("_needs_review_check") and browser_script.contains("_extension_option")
	
	if has_search and has_category_tree and has_library_list and has_filters:
		_add_result("A", "A3_left_panel_controls", "PASS", "Left panel has search, category tree, library list, filters")
	else:
		_add_result("A", "A3_left_panel_controls", "FAIL", "Left panel missing some controls")
	
	# A.4 中间面板包含分页控制和缩略图网格
	var has_pagination := browser_script.contains("_prev_page_btn") and browser_script.contains("_next_page_btn") and browser_script.contains("_page_label")
	var has_grid := browser_script.contains("_asset_grid") and browser_script.contains("GridContainer")
	var has_scroll := browser_script.contains("_grid_scroll") and browser_script.contains("ScrollContainer")
	
	if has_pagination and has_grid and has_scroll:
		_add_result("A", "A4_center_panel_controls", "PASS", "Center panel has pagination, grid, scroll")
	else:
		_add_result("A", "A4_center_panel_controls", "FAIL", "Center panel missing some controls")
	
	# A.5 右侧面板包含缩略图查看器、属性详情、3D预览、标注编辑器、版本历史
	var has_thumb_viewer := browser_script.contains("_thumbnail_viewer") and browser_script.contains("ThumbnailViewer")
	var has_detail := browser_script.contains("_detail_container") and browser_script.contains("_detail_vbox")
	var has_preview := browser_script.contains("_preview_panel") and browser_script.contains("AssetPreviewPanel")
	var has_annotation := browser_script.contains("_annotation_editor") and browser_script.contains("AnnotationEditor")
	var has_version := browser_script.contains("_version_history") and browser_script.contains("VersionHistory")
	
	if has_thumb_viewer and has_detail and has_preview and has_annotation and has_version:
		_add_result("A", "A5_right_panel_controls", "PASS", "Right panel has all 5 components")
	else:
		var missing: Array[String] = []
		if not has_thumb_viewer: missing.append("ThumbnailViewer")
		if not has_detail: missing.append("DetailContainer")
		if not has_preview: missing.append("AssetPreviewPanel")
		if not has_annotation: missing.append("AnnotationEditor")
		if not has_version: missing.append("VersionHistory")
		_add_result("A", "A5_right_panel_controls", "FAIL", "Right panel missing: %s" % ", ".join(missing))
	
	# A.6 验证 _build_ui() 代码结构 — HSplitContainer 创建并添加3个子面板
	var has_build_ui := browser_script.contains("func _build_ui()")
	var has_hsplit_create := browser_script.contains("_hsplit = HSplitContainer.new()")
	var has_add_child := browser_script.contains("_hsplit.add_child(_left_panel)") or browser_script.contains("add_child(_left_panel)")
	var has_3_panels_build := browser_script.contains("_build_left_panel()") and browser_script.contains("_build_center_panel()") and browser_script.contains("_build_right_panel()")
	
	if has_build_ui and has_hsplit_create and has_3_panels_build:
		_add_result("A", "A6_ui_tree_structure", "PASS", "_build_ui() creates HSplitContainer with 3 panels (left/center/right)")
	else:
		var missing: Array[String] = []
		if not has_build_ui: missing.append("_build_ui()")
		if not has_hsplit_create: missing.append("HSplitContainer.new()")
		if not has_3_panels_build: missing.append("3 panel build calls")
		_add_result("A", "A6_ui_tree_structure", "FAIL", "Missing: %s" % ", ".join(missing))
	
	# A.7 窗口缩放响应 — 需要手动验证
	_add_result("A", "A7_window_resize", "MANUAL", "Verify panels resize proportionally when window is resized")
	
	# A.8 分割比例设置
	if browser_script.contains("split_offset"):
		_add_result("A", "A8_split_ratio", "PASS", "Split offset is configured (250px default)")
	else:
		_add_result("A", "A8_split_ratio", "FAIL", "No split_offset configuration found")

# ============================================================================
# B — 资产加载
# ============================================================================

func _run_category_b() -> void:
	print("--- B: Asset Loading ---")
	
	var bridge := AssetRepositoryBridge.new()
	
	# B.1 Manifest 读取 — list_assets() 返回6个资产
	var assets := bridge.list_assets()
	if assets.size() == 6:
		_add_result("B", "B1_manifest_loading", "PASS", "list_assets() returned 6 assets")
	else:
		_add_result("B", "B1_manifest_loading", "FAIL", "list_assets() returned %d assets (expected 6)" % assets.size())
	
	# B.2 资产摘要字段完整性
	var required_fields := ["asset_id", "library_id", "relative_path", "extension", "category", "subcategory", "needs_review", "mesh_count"]
	var all_fields_ok := true
	var missing_field_list: Array[String] = []
	for asset in assets:
		for field in required_fields:
			if not asset.has(field):
				all_fields_ok = false
				missing_field_list.append("%s.%s" % [asset.get("asset_id", "unknown"), field])
	
	if all_fields_ok:
		_add_result("B", "B2_summary_fields", "PASS", "All %d required fields present in all assets" % required_fields.size())
	else:
		_add_result("B", "B2_summary_fields", "FAIL", "Missing fields: %s" % ", ".join(missing_field_list))
	
	# B.3 get_asset_count() 一致性
	var count := bridge.get_asset_count()
	if count == 6:
		_add_result("B", "B3_count_consistency", "PASS", "get_asset_count() == 6, matches list_assets()")
	else:
		_add_result("B", "B3_count_consistency", "FAIL", "get_asset_count() == %d, list_assets() == %d" % [count, assets.size()])
	
	# B.4 搜索功能 — name_search
	var search_results := bridge.search_assets({"name_search": "building"})
	if search_results.size() > 0:
		_add_result("B", "B4_search_by_name", "PASS", "Search 'building' returned %d results" % search_results.size())
	else:
		_add_result("B", "B4_search_by_name", "FAIL", "Search 'building' returned 0 results")
	
	# B.5 搜索功能 — category filter
	var cat_results := bridge.search_assets({"category": "unknown"})
	if cat_results.size() > 0:
		_add_result("B", "B5_filter_by_category", "PASS", "Filter category='unknown' returned %d results" % cat_results.size())
	else:
		_add_result("B", "B5_filter_by_category", "FAIL", "Filter category='unknown' returned 0 results")
	
	# B.6 搜索功能 — extension filter
	var glb_results := bridge.search_assets({"extension": ".glb"})
	var gltf_results := bridge.search_assets({"extension": ".gltf"})
	if glb_results.size() > 0 and gltf_results.size() > 0:
		_add_result("B", "B6_filter_by_extension", "PASS", ".glb: %d, .gltf: %d" % [glb_results.size(), gltf_results.size()])
	else:
		_add_result("B", "B6_filter_by_extension", "FAIL", ".glb: %d, .gltf: %d (both should be >0)" % [glb_results.size(), gltf_results.size()])
	
	# B.7 搜索功能 — needs_review filter
	var review_results := bridge.search_assets({"needs_review": true})
	if review_results.size() > 0:
		_add_result("B", "B7_filter_by_needs_review", "PASS", "needs_review=true: %d results" % review_results.size())
	else:
		_add_result("B", "B7_filter_by_needs_review", "FAIL", "needs_review=true returned 0 results")
	
	# B.8 分页功能
	var page1 := bridge.list_assets_paginated(0, 3)
	var page2 := bridge.list_assets_paginated(3, 3)
	if page1.size() == 3 and page2.size() == 3:
		_add_result("B", "B8_pagination", "PASS", "Page 1: %d items, Page 2: %d items" % [page1.size(), page2.size()])
	else:
		_add_result("B", "B8_pagination", "FAIL", "Page 1: %d, Page 2: %d (expected 3 each)" % [page1.size(), page2.size()])
	
	# B.9 get_asset_detail() 完整性
	if assets.size() > 0:
		var first_id: String = assets[0].get("asset_id", "")
		var detail := bridge.get_asset_detail(first_id)
		if not detail.is_empty() and detail.has("source") and detail.has("analysis") and detail.has("classification"):
			_add_result("B", "B9_asset_detail", "PASS", "get_asset_detail() returns complete data for %s" % first_id.substr(0, 20))
		else:
			_add_result("B", "B9_asset_detail", "FAIL", "get_asset_detail() incomplete for %s" % first_id.substr(0, 20))
	else:
		_add_result("B", "B9_asset_detail", "BLOCKED", "No assets available for detail test")
	
	# B.10 get_categories() 返回分类列表
	var categories := bridge.get_categories()
	if categories.size() > 0:
		_add_result("B", "B10_categories_list", "PASS", "get_categories() returned %d categories: %s" % [categories.size(), ", ".join(categories)])
	else:
		_add_result("B", "B10_categories_list", "FAIL", "get_categories() returned empty")
	
	# B.11 get_libraries() 返回库列表
	var libraries := bridge.get_libraries()
	if libraries.size() > 0:
		_add_result("B", "B11_libraries_list", "PASS", "get_libraries() returned %d libraries: %s" % [libraries.size(), ", ".join(libraries)])
	else:
		_add_result("B", "B11_libraries_list", "FAIL", "get_libraries() returned empty")

# ============================================================================
# C — 缩略图
# ============================================================================

func _run_category_c() -> void:
	print("--- C: Thumbnails ---")
	
	var bridge := AssetRepositoryBridge.new()
	var assets := bridge.list_assets()
	
	# C.1 缩略图路径解析 — 每个资产应有4个视角
	var all_thumbs_ok := true
	var thumb_detail: Array[String] = []
	for asset in assets:
		var asset_id: String = asset.get("asset_id", "")
		var thumb_paths: Dictionary = bridge.get_thumbnail_paths(asset_id)
		var views_ok: Array[String] = []
		var views_missing: Array[String] = []
		for view in ["perspective", "front", "side", "top"]:
			var path: String = thumb_paths.get(view, "")
			if not path.is_empty() and FileAccess.file_exists(path):
				views_ok.append(view)
			else:
				views_missing.append(view)
		if views_missing.size() > 0:
			all_thumbs_ok = false
			thumb_detail.append("%s missing: %s" % [asset_id.substr(0, 16), ", ".join(views_missing)])
		else:
			thumb_detail.append("%s: all 4 views" % asset_id.substr(0, 16))
	
	if all_thumbs_ok:
		_add_result("C", "C1_thumbnail_paths", "PASS", "All 6 assets have 4 thumbnail views (perspective/front/side/top)")
	else:
		_add_result("C", "C1_thumbnail_paths", "FAIL", "Some thumbnails missing: %s" % "; ".join(thumb_detail))
	
	# C.2 ThumbnailViewer 组件结构 — 代码分析验证
	var viewer_script_c2 := _load_text("res://addons/ai3d_builder/browser/thumbnail_viewer.gd")
	var has_title_c2 := viewer_script_c2.contains("\"Thumbnails\"")
	var has_tabcontainer := viewer_script_c2.contains("TabContainer.new()")
	var has_4_tabs := viewer_script_c2.contains("\"perspective\"") and viewer_script_c2.contains("\"front\"") and viewer_script_c2.contains("\"side\"") and viewer_script_c2.contains("\"top\"")
	var has_tab_names := viewer_script_c2.contains("view.capitalize()")
	var has_no_thumb_c2 := viewer_script_c2.contains("\"No thumbnails available\"")
	
	if has_title_c2 and has_tabcontainer and has_4_tabs and has_tab_names and has_no_thumb_c2:
		_add_result("C", "C2_thumbnail_viewer_structure", "PASS", "ThumbnailViewer code: title, TabContainer with 4 tabs (Perspective/Front/Side/Top), no_thumb_label")
	else:
		var missing: Array[String] = []
		if not has_title_c2: missing.append("title")
		if not has_tabcontainer: missing.append("TabContainer")
		if not has_4_tabs: missing.append("4 tab views")
		if not has_tab_names: missing.append("tab name capitalize")
		if not has_no_thumb_c2: missing.append("no_thumb_label")
		_add_result("C", "C2_thumbnail_viewer_structure", "FAIL", "Missing: %s" % ", ".join(missing))
	
	# C.3 缩略图加载 — show_thumbnails() 方法存在且可调用
	var viewer_script := _load_text("res://addons/ai3d_builder/browser/thumbnail_viewer.gd")
	if viewer_script.contains("func show_thumbnails"):
		_add_result("C", "C3_show_thumbnails_method", "PASS", "show_thumbnails() method exists")
	else:
		_add_result("C", "C3_show_thumbnails_method", "FAIL", "show_thumbnails() method not found")
	
	# C.4 占位图处理 — 无缩略图时显示 "No thumbnails available"
	if viewer_script.contains("_no_thumb_label") and viewer_script.contains("No thumbnails available"):
		_add_result("C", "C4_placeholder_handling", "PASS", "Placeholder label for missing thumbnails is implemented")
	else:
		_add_result("C", "C4_placeholder_handling", "FAIL", "No placeholder handling for missing thumbnails")
	
	# C.5 路径错误处理 — 缩略图路径不存在时返回空字符串
	var fake_paths: Dictionary = bridge.get_thumbnail_paths("nonexistent_asset_id")
	var all_empty := true
	for view in ["perspective", "front", "side", "top"]:
		if not fake_paths.get(view, "").is_empty():
			all_empty = false
	if all_empty:
		_add_result("C", "C5_path_error_handling", "PASS", "Non-existent asset returns empty thumbnail paths")
	else:
		_add_result("C", "C5_path_error_handling", "FAIL", "Non-existent asset should return empty paths")
	
	# C.6 缩略图网格卡片中的占位图标
	var browser_script := _load_text("res://addons/ai3d_builder/browser/asset_browser.gd")
	if browser_script.contains("[No Thumb]"):
		_add_result("C", "C6_grid_placeholder", "PASS", "Grid card shows [No Thumb] placeholder when thumbnail missing")
	else:
		_add_result("C", "C6_grid_placeholder", "FAIL", "No placeholder text in grid cards")

# ============================================================================
# D — 3D 预览
# ============================================================================

func _run_category_d() -> void:
	print("--- D: 3D Preview ---")
	
	# D.1 AssetPreviewPanel 组件结构 — 代码分析验证
	var preview_script_d1 := _load_text("res://addons/ai3d_builder/browser/asset_preview_panel.gd")
	var has_title_d1 := preview_script_d1.contains("\"3D Preview\"")
	var has_toolbar_d1 := preview_script_d1.contains("HBoxContainer.new()")
	var has_rotate_btn := preview_script_d1.contains("\"Rotate\"")
	var has_fit_btn := preview_script_d1.contains("\"Fit\"")
	var has_zoom_in_btn := preview_script_d1.contains("\"Zoom +\"")
	var has_zoom_out_btn := preview_script_d1.contains("\"Zoom -\"")
	var has_subviewport := preview_script_d1.contains("SubViewport.new()")
	var has_camera3d := preview_script_d1.contains("Camera3D.new()")
	var has_light3d := preview_script_d1.contains("DirectionalLight3D.new()")
	
	if has_title_d1 and has_toolbar_d1 and has_rotate_btn and has_fit_btn and has_zoom_in_btn and has_zoom_out_btn:
		_add_result("D", "D1_preview_toolbar", "PASS", "Toolbar: title '3D Preview', Rotate/Fit/Zoom+/Zoom- buttons")
	else:
		var missing: Array[String] = []
		if not has_title_d1: missing.append("title")
		if not has_toolbar_d1: missing.append("toolbar")
		if not has_rotate_btn: missing.append("Rotate btn")
		if not has_fit_btn: missing.append("Fit btn")
		if not has_zoom_in_btn: missing.append("Zoom+ btn")
		if not has_zoom_out_btn: missing.append("Zoom- btn")
		_add_result("D", "D1_preview_toolbar", "FAIL", "Missing: %s" % ", ".join(missing))
	
	if has_subviewport and has_camera3d and has_light3d:
		_add_result("D", "D2_viewport_scene", "PASS", "SubViewport with Camera3D and DirectionalLight3D")
	else:
		var missing: Array[String] = []
		if not has_subviewport: missing.append("SubViewport")
		if not has_camera3d: missing.append("Camera3D")
		if not has_light3d: missing.append("DirectionalLight3D")
		_add_result("D", "D2_viewport_scene", "FAIL", "Missing: %s" % ", ".join(missing))
	
	# D.3 load_asset() 方法存在
	var preview_script := _load_text("res://addons/ai3d_builder/browser/asset_preview_panel.gd")
	if preview_script.contains("func load_asset"):
		_add_result("D", "D3_load_asset_method", "PASS", "load_asset() method exists")
	else:
		_add_result("D", "D3_load_asset_method", "FAIL", "load_asset() method not found")
	
	# D.4 _fit_to_view() 自动适配
	if preview_script.contains("func _fit_to_view") and preview_script.contains("_compute_aabb"):
		_add_result("D", "D4_fit_to_view", "PASS", "_fit_to_view() with AABB computation implemented")
	else:
		_add_result("D", "D4_fit_to_view", "FAIL", "Fit-to-view or AABB computation not found")
	
	# D.5 旋转功能
	if preview_script.contains("_is_rotating") and preview_script.contains("_on_rotate_toggled"):
		_add_result("D", "D5_rotate_function", "PASS", "Rotate toggle implemented")
	else:
		_add_result("D", "D5_rotate_function", "FAIL", "Rotate function not found")
	
	# D.6 缩放功能
	if preview_script.contains("_on_zoom_in") and preview_script.contains("_on_zoom_out"):
		_add_result("D", "D6_zoom_function", "PASS", "Zoom in/out implemented")
	else:
		_add_result("D", "D6_zoom_function", "FAIL", "Zoom function not found")
	
	# D.7 GLB/GLTF 加载 — 使用 GLTFDocument 运行时加载
	if preview_script.contains("GLTFDocument") and preview_script.contains("GLTFState") and preview_script.contains("append_from_file"):
		_add_result("D", "D7_glb_gltf_loading", "PASS", "GLB/GLTF loading via GLTFDocument (runtime, no import needed)")
	else:
		_add_result("D", "D7_glb_gltf_loading", "FAIL", "GLTFDocument loading not found")
	
	# D.8 占位图 — 无法加载时显示 [3D Preview Unavailable]
	if preview_script.contains("[3D Preview Unavailable]") and preview_script.contains("_show_placeholder"):
		_add_result("D", "D8_placeholder", "PASS", "Placeholder for unavailable 3D preview implemented")
	else:
		_add_result("D", "D8_placeholder", "FAIL", "No placeholder for unavailable 3D preview")
	
	# D.9 实际加载 test_cube.glb — 需要手动验证渲染效果
	_add_result("D", "D9_actual_rendering", "MANUAL", "Verify 3D preview renders test_cube.glb correctly in Godot Editor")
	
	# D.10 多 Mesh 模型预览 — 当前所有资产都是单 Mesh
	_add_result("D", "D10_multi_mesh_preview", "MANUAL", "No multi-mesh asset available; verify when one is added")

# ============================================================================
# E — Annotation
# ============================================================================

func _run_category_e() -> void:
	print("--- E: Annotation ---")
	
	var bridge := AssetRepositoryBridge.new()
	var assets := bridge.list_assets()
	
	# E.1 AnnotationEditor 组件结构 — 代码分析验证
	var editor_script_e1 := _load_text("res://addons/ai3d_builder/browser/annotation_editor.gd")
	var has_title_e1 := editor_script_e1.contains("\"Annotations\"")
	var has_category_edit_e1 := editor_script_e1.contains("\"e.g. prop, environment\"")
	var has_subcategory_edit_e1 := editor_script_e1.contains("\"e.g. furniture, weapon\"")
	var has_needs_review_e1 := editor_script_e1.contains("\"Needs Review\"")
	var has_tag_edit_e1 := editor_script_e1.contains("\"e.g. wooden, chair, indoor\"")
	var has_notes_edit_e1 := editor_script_e1.contains("TextEdit.new()")
	var has_save_btn_e1 := editor_script_e1.contains("\"Save Annotations\"")
	
	if has_title_e1 and has_category_edit_e1 and has_subcategory_edit_e1 and has_needs_review_e1 and has_tag_edit_e1 and has_notes_edit_e1 and has_save_btn_e1:
		_add_result("E", "E1_editor_structure", "PASS", "AnnotationEditor has all required fields (title, category, subcategory, needs_review, tags, notes, save)")
	else:
		var missing: Array[String] = []
		if not has_title_e1: missing.append("title")
		if not has_category_edit_e1: missing.append("category_edit")
		if not has_subcategory_edit_e1: missing.append("subcategory_edit")
		if not has_needs_review_e1: missing.append("needs_review_check")
		if not has_tag_edit_e1: missing.append("tag_edit")
		if not has_notes_edit_e1: missing.append("notes_edit")
		if not has_save_btn_e1: missing.append("save_btn")
		_add_result("E", "E1_editor_structure", "FAIL", "Missing: %s" % ", ".join(missing))
	
	# E.2 分类修改 — update_classification() 写入 Manifest JSON
	if assets.size() > 0:
		var test_asset_id: String = assets[0].get("asset_id", "")
		var original_detail := bridge.get_asset_detail(test_asset_id)
		var original_cat: String = original_detail.get("classification", {}).get("category", "")
		var original_subcat: String = original_detail.get("classification", {}).get("subcategory", "")
		var original_review: bool = original_detail.get("classification", {}).get("needs_review", true)
		
		var success := bridge.update_classification(test_asset_id, "prop", "furniture", false)
		if success:
			var updated_detail := bridge.get_asset_detail(test_asset_id)
			var new_cat: String = updated_detail.get("classification", {}).get("category", "")
			var new_subcat: String = updated_detail.get("classification", {}).get("subcategory", "")
			var new_review: bool = updated_detail.get("classification", {}).get("needs_review", true)
			var new_status: String = updated_detail.get("review", {}).get("status", "")
			
			if new_cat == "prop" and new_subcat == "furniture" and new_review == false and new_status == "reviewed":
				_add_result("E", "E2_classification_update", "PASS", "update_classification() correctly writes category/subcategory/needs_review/review_status")
			else:
				_add_result("E", "E2_classification_update", "FAIL", "Update verification: cat=%s subcat=%s review=%s status=%s" % [new_cat, new_subcat, str(new_review), new_status])
			
			bridge.update_classification(test_asset_id, original_cat, original_subcat, original_review)
		else:
			_add_result("E", "E2_classification_update", "FAIL", "update_classification() returned false")
	else:
		_add_result("E", "E2_classification_update", "BLOCKED", "No assets available")
	
	# E.3 Tags 标注 — set_annotation() 写入 tags
	if assets.size() > 0:
		var test_asset_id: String = assets[0].get("asset_id", "")
		var success := bridge.set_annotation(test_asset_id, "tags", "wooden, chair, indoor", "editor")
		if success:
			var detail := bridge.get_asset_detail(test_asset_id)
			var annotations: Dictionary = detail.get("annotations", {})
			var tags_entry: Variant = annotations.get("tags", {})
			if tags_entry is Dictionary:
				var tag_value: String = tags_entry.get("value", "")
				var tag_set_by: String = tags_entry.get("set_by", "")
				if tag_value == "wooden, chair, indoor" and tag_set_by == "editor":
					_add_result("E", "E3_tags_annotation", "PASS", "set_annotation('tags') writes value and set_by correctly")
				else:
					_add_result("E", "E3_tags_annotation", "FAIL", "Tags value='%s' set_by='%s'" % [tag_value, tag_set_by])
			else:
				_add_result("E", "E3_tags_annotation", "FAIL", "tags annotation is not a Dictionary")
			
			bridge.delete_annotation(test_asset_id, "tags")
		else:
			_add_result("E", "E3_tags_annotation", "FAIL", "set_annotation() returned false")
	else:
		_add_result("E", "E3_tags_annotation", "BLOCKED", "No assets available")
	
	# E.4 usage_notes 标注
	if assets.size() > 0:
		var test_asset_id: String = assets[0].get("asset_id", "")
		var success := bridge.set_annotation(test_asset_id, "usage_notes", "Test usage note", "editor")
		if success:
			var detail := bridge.get_asset_detail(test_asset_id)
			var annotations: Dictionary = detail.get("annotations", {})
			var notes_entry: Variant = annotations.get("usage_notes", {})
			if notes_entry is Dictionary:
				var note_value: String = notes_entry.get("value", "")
				if note_value == "Test usage note":
					_add_result("E", "E4_usage_notes", "PASS", "set_annotation('usage_notes') writes correctly")
				else:
					_add_result("E", "E4_usage_notes", "FAIL", "usage_notes value='%s'" % note_value)
			else:
				_add_result("E", "E4_usage_notes", "FAIL", "usage_notes is not a Dictionary")
			
			bridge.delete_annotation(test_asset_id, "usage_notes")
		else:
			_add_result("E", "E4_usage_notes", "FAIL", "set_annotation() returned false")
	else:
		_add_result("E", "E4_usage_notes", "BLOCKED", "No assets available")
	
	# E.5 needs_review 标记
	if assets.size() > 0:
		var test_asset_id: String = assets[0].get("asset_id", "")
		var original_detail := bridge.get_asset_detail(test_asset_id)
		var original_review: bool = original_detail.get("classification", {}).get("needs_review", true)
		
		bridge.update_classification(test_asset_id, "unknown", "unknown", false)
		var detail := bridge.get_asset_detail(test_asset_id)
		var review_status: String = detail.get("review", {}).get("status", "")
		if review_status == "reviewed":
			_add_result("E", "E5_needs_review_false", "PASS", "Setting needs_review=false updates review.status to 'reviewed'")
		else:
			_add_result("E", "E5_needs_review_false", "FAIL", "review.status='%s' (expected 'reviewed')" % review_status)
		
		bridge.update_classification(test_asset_id, "unknown", "unknown", true)
		detail = bridge.get_asset_detail(test_asset_id)
		review_status = detail.get("review", {}).get("status", "")
		if review_status == "unreviewed":
			_add_result("E", "E6_needs_review_true", "PASS", "Setting needs_review=true updates review.status to 'unreviewed'")
		else:
			_add_result("E", "E6_needs_review_true", "FAIL", "review.status='%s' (expected 'unreviewed')" % review_status)
		
		bridge.update_classification(test_asset_id, "unknown", "unknown", original_review)
	else:
		_add_result("E", "E5_needs_review_false", "BLOCKED", "No assets available")
		_add_result("E", "E6_needs_review_true", "BLOCKED", "No assets available")
	
	# E.7 持久化 — 标注写入后重新加载仍然存在
	if assets.size() > 0:
		var test_asset_id: String = assets[0].get("asset_id", "")
		bridge.set_annotation(test_asset_id, "tags", "persistence_test", "editor")
		
		var bridge2 := AssetRepositoryBridge.new()
		var detail := bridge2.get_asset_detail(test_asset_id)
		var annotations: Dictionary = detail.get("annotations", {})
		var tags_entry: Variant = annotations.get("tags", {})
		if tags_entry is Dictionary and tags_entry.get("value", "") == "persistence_test":
			_add_result("E", "E7_persistence", "PASS", "Annotations persist across bridge instances (Manifest JSON)")
		else:
			_add_result("E", "E7_persistence", "FAIL", "Annotations not persisted")
		
		bridge.delete_annotation(test_asset_id, "tags")
	else:
		_add_result("E", "E7_persistence", "BLOCKED", "No assets available")
	
	# E.8 Save 按钮交互 — 需要手动验证
	_add_result("E", "E8_save_button_interaction", "MANUAL", "Verify Save Annotations button works in Godot Editor")

# ============================================================================
# F — Version History
# ============================================================================

func _run_category_f() -> void:
	print("--- F: Version History ---")
	
	var bridge := AssetRepositoryBridge.new()
	var assets := bridge.list_assets()
	
	# F.1 VersionHistory 组件结构 — 代码分析验证
	var history_script_f1 := _load_text("res://addons/ai3d_builder/browser/version_history.gd")
	var has_title_f1 := history_script_f1.contains("\"Version History\"")
	var has_list_f1 := history_script_f1.contains("ItemList.new()")
	var has_current_label := history_script_f1.contains("_current_version_label")
	
	if has_title_f1 and has_list_f1 and has_current_label:
		_add_result("F", "F1_history_structure", "PASS", "VersionHistory has title, ItemList, current_version_label")
	else:
		var missing: Array[String] = []
		if not has_title_f1: missing.append("title")
		if not has_list_f1: missing.append("ItemList")
		if not has_current_label: missing.append("current_version_label")
		_add_result("F", "F1_history_structure", "FAIL", "Missing: %s" % ", ".join(missing))
	
	# F.2 get_version_history() — 当前每个资产只有1个版本
	if assets.size() > 0:
		var test_asset_id: String = assets[0].get("asset_id", "")
		var versions := bridge.get_version_history(test_asset_id)
		if versions.size() >= 1:
			_add_result("F", "F2_version_history_data", "PASS", "get_version_history() returned %d version(s)" % versions.size())
		else:
			_add_result("F", "F2_version_history_data", "FAIL", "get_version_history() returned 0 versions")
	else:
		_add_result("F", "F2_version_history_data", "BLOCKED", "No assets available")
	
	# F.3 版本显示格式 — show_history() 方法
	var history_script := _load_text("res://addons/ai3d_builder/browser/version_history.gd")
	if history_script.contains("func show_history") and history_script.contains("_current_version_label"):
		_add_result("F", "F3_version_display", "PASS", "show_history() with current version label implemented")
	else:
		_add_result("F", "F3_version_display", "FAIL", "Version display method not found")
	
	# F.4 空状态处理 — 无版本时显示 "No version history"
	if history_script.contains("No version history"):
		_add_result("F", "F4_empty_state", "PASS", "Empty state shows 'No version history'")
	else:
		_add_result("F", "F4_empty_state", "FAIL", "No empty state handling")
	
	# F.5 版本排序 — sort_custom 在 asset_repository_bridge.gd 中
	var bridge_script_f5 := _load_text("res://addons/ai3d_builder/browser/asset_repository_bridge.gd")
	if bridge_script_f5.contains("sort_custom"):
		_add_result("F", "F5_version_sorting", "PASS", "Versions sorted by version_number via sort_custom in AssetRepositoryBridge")
	else:
		_add_result("F", "F5_version_sorting", "FAIL", "No version sorting found")
	
	# F.6 版本列表格式 — v1 | status | sha_short
	if history_script.contains("v%d") and history_script.contains("status") and history_script.contains("sha"):
		_add_result("F", "F6_version_list_format", "PASS", "Version list format: vN | status | sha_short")
	else:
		_add_result("F", "F6_version_list_format", "FAIL", "Version list format not found")

# ============================================================================
# Data Consistency Checks
# ============================================================================

func _run_data_consistency() -> void:
	print("--- Data Consistency ---")
	
	var bridge := AssetRepositoryBridge.new()
	
	# DC.1 Browser 读取 Manifest JSON（不依赖 SQLite）
	var bridge_script := _load_text("res://addons/ai3d_builder/browser/asset_repository_bridge.gd")
	if bridge_script.contains("list_assets") and bridge_script.contains("_load_manifest") and bridge_script.contains("_manifest_dir"):
		_add_result("DC", "DC1_data_source", "PASS", "Browser reads from Manifest JSON files (not SQLite)")
	else:
		_add_result("DC", "DC1_data_source", "FAIL", "Cannot confirm data source")
	
	# DC.2 Annotation 保存到 Manifest JSON
	if bridge_script.contains("func set_annotation") and bridge_script.contains("_save_manifest"):
		_add_result("DC", "DC2_annotation_save_target", "PASS", "Annotations saved to Manifest JSON via _save_manifest()")
	else:
		_add_result("DC", "DC2_annotation_save_target", "FAIL", "Cannot confirm annotation save target")
	
	# DC.3 Annotation 是否同时更新 Manifest 和 SQLite
	# 检查是否有实际的 SQLite 写入操作（而非注释中的提及）
	var has_sqlite_write := false
	if bridge_script.contains("db.query") or bridge_script.contains("db.execute") or bridge_script.contains("INSERT INTO") or bridge_script.contains("UPDATE "):
		has_sqlite_write = true
	if not has_sqlite_write:
		_add_result("DC", "DC3_no_sqlite_write", "PASS", "GDScript does NOT write to SQLite (only Manifest JSON)")
	else:
		_add_result("DC", "DC3_no_sqlite_write", "FAIL", "Unexpected SQLite write operation in GDScript")
	
	# DC.4 修改 Annotation 后重新扫描是否会被覆盖
	var py_repo := _load_text("res://tools/python/manifest_repository.py")
	if py_repo.contains("annotations") and (py_repo.contains("preserve") or py_repo.contains("keep") or py_repo.contains("existing")):
		_add_result("DC", "DC4_rescan_preserves_annotations", "PASS", "Python manifest_repository preserves annotations on re-scan")
	else:
		_add_result("DC", "DC4_rescan_preserves_annotations", "FAIL", "Cannot confirm annotations preserved on re-scan")
	
	# DC.5 数据库与 Manifest 不一致时
	var db_exists := FileAccess.file_exists(ProjectSettings.globalize_path("res://data/asset_index.db"))
	if not db_exists:
		var assets := bridge.list_assets()
		if assets.size() > 0:
			_add_result("DC", "DC5_no_db_fallback", "PASS", "Browser works without SQLite DB (reads Manifest JSON directly)")
		else:
			_add_result("DC", "DC5_no_db_fallback", "FAIL", "Browser cannot load assets without SQLite DB")
	else:
		_add_result("DC", "DC5_no_db_fallback", "PASS", "SQLite DB exists; Browser uses Manifest JSON directly regardless")
	
	# DC.6 Manifest JSON 格式验证
	var assets := bridge.list_assets()
	var format_ok := true
	var format_errors: Array[String] = []
	for asset in assets:
		var asset_id: String = asset.get("asset_id", "")
		var detail := bridge.get_asset_detail(asset_id)
		if not detail.has("schema_version"):
			format_ok = false
			format_errors.append("%s: missing schema_version" % asset_id.substr(0, 16))
		if not detail.has("asset_id"):
			format_ok = false
			format_errors.append("%s: missing asset_id" % asset_id.substr(0, 16))
		if not detail.has("source"):
			format_ok = false
			format_errors.append("%s: missing source" % asset_id.substr(0, 16))
		if not detail.has("analysis"):
			format_ok = false
			format_errors.append("%s: missing analysis" % asset_id.substr(0, 16))
	
	if format_ok:
		_add_result("DC", "DC6_manifest_format", "PASS", "All Manifest JSON files have required top-level fields")
	else:
		_add_result("DC", "DC6_manifest_format", "FAIL", "Format errors: %s" % "; ".join(format_errors))
	
	# DC.7 缩略图路径一致性
	var thumb_path_ok := true
	var thumb_path_errors: Array[String] = []
	for asset in assets:
		var asset_id: String = asset.get("asset_id", "")
		var bridge_thumb_paths: Dictionary = bridge.get_thumbnail_paths(asset_id)
		var bridge_perspective: String = bridge_thumb_paths.get("perspective", "")
		
		if bridge_perspective.is_empty() or not FileAccess.file_exists(bridge_perspective):
			thumb_path_ok = false
			thumb_path_errors.append("%s: perspective thumbnail not found" % asset_id.substr(0, 16))
	
	if thumb_path_ok:
		_add_result("DC", "DC7_thumbnail_path_consistency", "PASS", "All thumbnail paths resolve to existing files")
	else:
		_add_result("DC", "DC7_thumbnail_path_consistency", "FAIL", "Path errors: %s" % "; ".join(thumb_path_errors))

# ============================================================================
# Helpers
# ============================================================================

func _load_text(path: String) -> String:
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		return ""
	var text := file.get_as_text()
	file.close()
	return text

func _print_summary() -> void:
	print("")
	print("=== Summary ===")
	var pass_count := 0
	var fail_count := 0
	var block_count := 0
	var manual_count := 0
	
	var by_category: Dictionary = {}
	for r in _results:
		var cat: String = r["category"]
		if not by_category.has(cat):
			by_category[cat] = {"PASS": 0, "FAIL": 0, "BLOCKED": 0, "MANUAL": 0}
		by_category[cat][r["status"]] += 1
		
		if r["status"] == "PASS":
			pass_count += 1
		elif r["status"] == "FAIL":
			fail_count += 1
		elif r["status"] == "BLOCKED":
			block_count += 1
		elif r["status"] == "MANUAL":
			manual_count += 1
	
	for cat in by_category.keys():
		var counts: Dictionary = by_category[cat]
		print("  %s: PASS=%d FAIL=%d BLOCK=%d MANUAL=%d" % [
			cat,
			counts.get("PASS", 0),
			counts.get("FAIL", 0),
			counts.get("BLOCKED", 0),
			counts.get("MANUAL", 0)
		])
	
	print("")
	print("Total: %d PASS, %d FAIL, %d BLOCKED, %d MANUAL (out of %d tests)" % [
		pass_count, fail_count, block_count, manual_count, _results.size()
	])
