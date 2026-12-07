@tool
class_name AssetBrowser
extends Control

## Phase 2B — Asset Browser 主界面
## 三面板布局：左侧分类/过滤，中间缩略图网格，右侧属性详情

signal asset_selected(asset_id: String)

var _bridge: AssetRepositoryBridge
var _left_panel: PanelContainer
var _center_panel: PanelContainer
var _right_panel: PanelContainer
var _hsplit: HSplitContainer

# 左侧面板控件
var _category_tree: Tree
var _library_list: ItemList
var _filter_options: VBoxContainer
var _search_edit: LineEdit
var _needs_review_check: CheckBox
var _extension_option: OptionButton

# 中间面板控件
var _asset_grid: GridContainer
var _grid_scroll: ScrollContainer
var _page_label: Label
var _prev_page_btn: Button
var _next_page_btn: Button
var _current_page: int = 0
var _page_size: int = 24
var _total_assets: int = 0
var _filtered_assets: Array[Dictionary] = []

# 右侧面板控件
var _right_tab_container: TabContainer
var _detail_container: ScrollContainer
var _detail_vbox: VBoxContainer
var _thumbnail_viewer: ThumbnailViewer
var _annotation_editor: AnnotationEditor
var _version_history: VersionHistory
var _preview_panel: AssetPreviewPanel
var _classification_inspector: ClassificationInspector
var _classification_editor: ClassificationEditor

# 当前选中
var _selected_asset_id: String = ""
var _current_filters: Dictionary = {}

func _ready() -> void:
    _bridge = AssetRepositoryBridge.new()
    _build_ui()
    _refresh_data()

func _build_ui() -> void:
    ## 构建三面板布局
    _hsplit = HSplitContainer.new()
    _hsplit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _hsplit.size_flags_vertical = Control.SIZE_EXPAND_FILL
    add_child(_hsplit)

    _build_left_panel()
    _build_center_panel()
    _build_right_panel()

    # 设置分割比例
    _hsplit.split_offset = 250

# ============================================================================
# Left Panel — Categories, Libraries, Filters
# ============================================================================

func _build_left_panel() -> void:
    _left_panel = PanelContainer.new()
    _left_panel.custom_minimum_size = Vector2(220, 0)
    _hsplit.add_child(_left_panel)

    var vbox := VBoxContainer.new()
    _left_panel.add_child(vbox)

    # 搜索框
    var search_label := Label.new()
    search_label.text = "Search:"
    vbox.add_child(search_label)

    _search_edit = LineEdit.new()
    _search_edit.placeholder_text = "Asset name..."
    _search_edit.text_changed.connect(_on_search_changed)
    vbox.add_child(_search_edit)

    vbox.add_child(HSeparator.new())

    # 分类树
    var cat_label := Label.new()
    cat_label.text = "Categories:"
    cat_label.add_theme_font_size_override("font_size", 13)
    vbox.add_child(cat_label)

    _category_tree = Tree.new()
    _category_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
    _category_tree.custom_minimum_size = Vector2(0, 150)
    _category_tree.item_selected.connect(_on_category_selected)
    vbox.add_child(_category_tree)

    vbox.add_child(HSeparator.new())

    # 库列表
    var lib_label := Label.new()
    lib_label.text = "Libraries:"
    lib_label.add_theme_font_size_override("font_size", 13)
    vbox.add_child(lib_label)

    _library_list = ItemList.new()
    _library_list.size_flags_vertical = Control.SIZE_EXPAND_FILL
    _library_list.custom_minimum_size = Vector2(0, 100)
    _library_list.item_selected.connect(_on_library_selected)
    vbox.add_child(_library_list)

    vbox.add_child(HSeparator.new())

    # 过滤选项
    var filter_label := Label.new()
    filter_label.text = "Filters:"
    filter_label.add_theme_font_size_override("font_size", 13)
    vbox.add_child(filter_label)

    _filter_options = VBoxContainer.new()
    vbox.add_child(_filter_options)

    _needs_review_check = CheckBox.new()
    _needs_review_check.text = "Needs review only"
    _needs_review_check.toggled.connect(_on_filter_changed)
    _filter_options.add_child(_needs_review_check)

    var ext_label := Label.new()
    ext_label.text = "Extension:"
    _filter_options.add_child(ext_label)

    _extension_option = OptionButton.new()
    _extension_option.add_item("All")
    _extension_option.add_item(".glb")
    _extension_option.add_item(".gltf")
    _extension_option.item_selected.connect(_on_filter_changed)
    _filter_options.add_child(_extension_option)

# ============================================================================
# Center Panel — Asset Thumbnail Grid
# ============================================================================

func _build_center_panel() -> void:
    _center_panel = PanelContainer.new()
    _center_panel.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _hsplit.add_child(_center_panel)

    var vbox := VBoxContainer.new()
    _center_panel.add_child(vbox)

    # 分页控制
    var page_bar := HBoxContainer.new()
    vbox.add_child(page_bar)

    _prev_page_btn = Button.new()
    _prev_page_btn.text = "◀"
    _prev_page_btn.disabled = true
    _prev_page_btn.pressed.connect(_on_prev_page)
    page_bar.add_child(_prev_page_btn)

    _page_label = Label.new()
    _page_label.text = "Page 1"
    _page_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _page_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
    page_bar.add_child(_page_label)

    _next_page_btn = Button.new()
    _next_page_btn.text = "▶"
    _next_page_btn.disabled = true
    _next_page_btn.pressed.connect(_on_next_page)
    page_bar.add_child(_next_page_btn)

    # 缩略图网格
    _grid_scroll = ScrollContainer.new()
    _grid_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
    vbox.add_child(_grid_scroll)

    _asset_grid = GridContainer.new()
    _asset_grid.columns = 4
    _asset_grid.add_theme_constant_override("h_separation", 8)
    _asset_grid.add_theme_constant_override("v_separation", 8)
    _grid_scroll.add_child(_asset_grid)

# ============================================================================
# Right Panel — Asset Properties, Annotations, Version History
# ============================================================================

func _build_right_panel() -> void:
    _right_panel = PanelContainer.new()
    _right_panel.custom_minimum_size = Vector2(320, 0)
    _hsplit.add_child(_right_panel)

    _right_tab_container = TabContainer.new()
    _right_tab_container.size_flags_vertical = Control.SIZE_EXPAND_FILL
    _right_panel.add_child(_right_tab_container)

    # === Tab 1: Overview ===
    var overview_tab := VBoxContainer.new()
    overview_tab.name = "Overview"
    _right_tab_container.add_child(overview_tab)

    _thumbnail_viewer = ThumbnailViewer.new()
    overview_tab.add_child(_thumbnail_viewer)

    _detail_container = ScrollContainer.new()
    _detail_container.size_flags_vertical = Control.SIZE_EXPAND_FILL
    overview_tab.add_child(_detail_container)

    _detail_vbox = VBoxContainer.new()
    _detail_container.add_child(_detail_vbox)

    _preview_panel = AssetPreviewPanel.new()
    _preview_panel.custom_minimum_size = Vector2(0, 200)
    overview_tab.add_child(_preview_panel)

    # === Tab 2: Classification ===
    var classification_tab := VBoxContainer.new()
    classification_tab.name = "Classification"
    _right_tab_container.add_child(classification_tab)

    _classification_inspector = ClassificationInspector.new()
    classification_tab.add_child(_classification_inspector)

    _classification_editor = ClassificationEditor.new()
    _classification_editor.classification_changed.connect(_on_classification_changed)
    classification_tab.add_child(_classification_editor)

    # === Tab 3: Candidates (placeholder for Step 5) ===
    var candidates_tab := Label.new()
    candidates_tab.name = "Candidates"
    candidates_tab.text = "Candidate Review\n(Coming in Step 5)"
    candidates_tab.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
    candidates_tab.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
    candidates_tab.add_theme_color_override("font_color", Color(0.5, 0.5, 0.5))
    _right_tab_container.add_child(candidates_tab)

    # === Tab 4: History (placeholder for Step 6) ===
    var history_tab := Label.new()
    history_tab.name = "History"
    history_tab.text = "Classification History\n(Coming in Step 6)"
    history_tab.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
    history_tab.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
    history_tab.add_theme_color_override("font_color", Color(0.5, 0.5, 0.5))
    _right_tab_container.add_child(history_tab)

    # === Tab 5: Annotations ===
    var annotations_tab := VBoxContainer.new()
    annotations_tab.name = "Annotations"
    _right_tab_container.add_child(annotations_tab)

    _annotation_editor = AnnotationEditor.new()
    annotations_tab.add_child(_annotation_editor)

    # === Tab 6: Version ===
    var version_tab := VBoxContainer.new()
    version_tab.name = "Version"
    _right_tab_container.add_child(version_tab)

    _version_history = VersionHistory.new()
    version_tab.add_child(_version_history)

# ============================================================================
# Data Refresh
# ============================================================================

func _refresh_data() -> void:
    ## 刷新所有数据
    _refresh_categories()
    _refresh_libraries()
    _refresh_asset_grid()

func _refresh_categories() -> void:
    _category_tree.clear()
    var root := _category_tree.create_item()
    root.set_text(0, "All Categories")
    root.set_metadata(0, {"category": "", "subcategory": ""})

    var categories := _bridge.get_categories()
    for cat in categories:
        var cat_item := _category_tree.create_item(root)
        cat_item.set_text(0, cat)
        cat_item.set_metadata(0, {"category": cat, "subcategory": ""})

func _refresh_libraries() -> void:
    _library_list.clear()
    _library_list.add_item("All Libraries")
    _library_list.set_item_metadata(0, "")

    var libraries := _bridge.get_libraries()
    for i in range(libraries.size()):
        _library_list.add_item(libraries[i])
        _library_list.set_item_metadata(i + 1, libraries[i])

func _refresh_asset_grid() -> void:
    ## 刷新资产网格（应用过滤+分页）
    _apply_filters()
    _total_assets = _filtered_assets.size()
    _current_page = 0
    _render_grid_page()

func _apply_filters() -> void:
    ## 应用当前过滤条件
    _current_filters = {}

    # 搜索文本
    if not _search_edit.text.is_empty():
        _current_filters["name_search"] = _search_edit.text

    # 分类
    var selected := _category_tree.get_selected()
    if selected != null:
        var meta: Dictionary = selected.get_metadata(0)
        if meta.get("category", "") != "":
            _current_filters["category"] = meta["category"]
        if meta.get("subcategory", "") != "":
            _current_filters["subcategory"] = meta["subcategory"]

    # 库
    var lib_idx := _library_list.get_selected_items()
    if lib_idx.size() > 0 and lib_idx[0] > 0:
        _current_filters["library_id"] = _library_list.get_item_metadata(lib_idx[0])

    # 需要审查
    if _needs_review_check.button_pressed:
        _current_filters["needs_review"] = true

    # 扩展名
    var ext_idx := _extension_option.selected
    if ext_idx > 0:
        _current_filters["extension"] = _extension_option.get_item_text(ext_idx)

    _filtered_assets = _bridge.search_assets(_current_filters)

func _render_grid_page() -> void:
    ## 渲染当前页的缩略图网格
    for child in _asset_grid.get_children():
        child.queue_free()

    var start := _current_page * _page_size
    var end: int = min(start + _page_size, _filtered_assets.size())

    for i in range(start, end):
        var asset: Dictionary = _filtered_assets[i]
        var card := _create_asset_card(asset)
        _asset_grid.add_child(card)

    # 更新分页控件
    var total_pages: int = max(1, ceili(float(_total_assets) / float(_page_size)))
    _page_label.text = "Page %d / %d (%d assets)" % [_current_page + 1, total_pages, _total_assets]
    _prev_page_btn.disabled = _current_page == 0
    _next_page_btn.disabled = _current_page >= total_pages - 1

func _create_asset_card(asset: Dictionary) -> Control:
    ## 创建单个资产卡片（缩略图 + 名称）
    var card := VBoxContainer.new()
    card.custom_minimum_size = Vector2(120, 140)
    card.mouse_filter = Control.MOUSE_FILTER_PASS

    var asset_id: String = asset.get("asset_id", "")
    var thumb_paths: Dictionary = _bridge.get_thumbnail_paths(asset_id)

    # 缩略图
    var thumb := TextureRect.new()
    thumb.custom_minimum_size = Vector2(100, 100)
    thumb.expand_mode = TextureRect.EXPAND_FIT_WIDTH_PROPORTIONAL
    thumb.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED

    var perspective_path: String = thumb_paths.get("perspective", "")
    if not perspective_path.is_empty() and FileAccess.file_exists(perspective_path):
        var image := Image.load_from_file(perspective_path)
        if image != null:
            var texture := ImageTexture.create_from_image(image)
            thumb.texture = texture
    else:
        # 无缩略图时显示占位图标
        var placeholder := Label.new()
        placeholder.text = "[No Thumb]"
        placeholder.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
        placeholder.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
        placeholder.custom_minimum_size = Vector2(100, 100)
        card.add_child(placeholder)
        card.add_child(thumb)
        thumb.visible = false
        # 用占位替代
        placeholder.name = "ThumbnailPlaceholder"
        _setup_card_click(card, asset_id)
        _add_name_label(card, asset)
        return card

    card.add_child(thumb)

    _setup_card_click(card, asset_id)
    _add_name_label(card, asset)
    return card

func _setup_card_click(card: Control, asset_id: String) -> void:
    card.set_meta("asset_id", asset_id)
    card.gui_input.connect(_on_card_input.bind(asset_id))

func _add_name_label(card: VBoxContainer, asset: Dictionary) -> void:
    var name_label := Label.new()
    var rel_path: String = asset.get("relative_path", "")
    name_label.text = rel_path.get_file()
    name_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
    name_label.add_theme_font_size_override("font_size", 10)
    name_label.clip_text = true
    name_label.custom_minimum_size = Vector2(100, 0)
    card.add_child(name_label)

    var cat_label := Label.new()
    cat_label.text = asset.get("category", "unknown")
    cat_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
    cat_label.add_theme_font_size_override("font_size", 9)
    cat_label.add_theme_color_override("font_color", Color(0.6, 0.6, 0.6))
    card.add_child(cat_label)

func _on_card_input(event: InputEvent, asset_id: String) -> void:
    if event is InputEventMouseButton:
        if event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
            _select_asset(asset_id)

# ============================================================================
# Asset Selection
# ============================================================================

func _select_asset(asset_id: String) -> void:
    _selected_asset_id = asset_id
    asset_selected.emit(asset_id)
    _refresh_detail_panel()

func _refresh_detail_panel() -> void:
    ## 刷新右侧详情面板
    if _selected_asset_id.is_empty():
        return

    var detail := _bridge.get_asset_detail(_selected_asset_id)
    if detail.is_empty():
        return

    # 清空旧内容
    for child in _detail_vbox.get_children():
        child.queue_free()

    # 基本信息
    _add_detail_section("Asset Info", [
        "ID: " + detail.get("asset_id", ""),
        "Path: " + detail.get("source", {}).get("relative_path", ""),
        "Library: " + detail.get("source", {}).get("library_id", ""),
        "Extension: " + detail.get("source", {}).get("extension", ""),
        "SHA-256: " + detail.get("source", {}).get("sha256", "").substr(0, 16) + "...",
        "File Size: " + str(detail.get("source", {}).get("file_size_bytes", 0)) + " bytes",
    ])

    # 几何信息
    var analysis: Dictionary = detail.get("analysis", {})
    var bounds: Dictionary = analysis.get("bounds", {})
    _add_detail_section("Geometry", [
        "Mesh Count: " + str(analysis.get("mesh_count", 0)),
        "Node Count: " + str(analysis.get("node_count", 0)),
        "Bounds Min: " + str(bounds.get("min", [0, 0, 0])),
        "Bounds Max: " + str(bounds.get("max", [0, 0, 0])),
        "Dimensions: " + str(bounds.get("dimensions", [0, 0, 0])),
    ])

    # 材质信息
    var materials: Array = analysis.get("materials", [])
    var mat_lines: Array[String] = ["Material Count: " + str(materials.size())]
    for i in range(materials.size()):
        var mat: Dictionary = materials[i]
        mat_lines.append("  [%d] %s (alpha=%s)" % [
            i,
            mat.get("name", "unnamed"),
            mat.get("alpha_mode", "OPAQUE")
        ])
    _add_detail_section("Materials", mat_lines)

    # 坐标系
    var coord: Dictionary = analysis.get("coordinate_frame", {})
    _add_detail_section("Coordinate Frame", [
        "Up Axis: " + coord.get("up_axis", ""),
        "Forward Axis: " + coord.get("forward_axis", ""),
        "Unit: " + coord.get("unit", ""),
    ])

    # 分类
    var classification: Dictionary = detail.get("classification", {})
    _add_detail_section("Classification", [
        "Category: " + classification.get("category", "unknown"),
        "Subcategory: " + classification.get("subcategory", "unknown"),
        "Confidence: " + str(classification.get("confidence", 0.0)),
        "Needs Review: " + str(classification.get("needs_review", true)),
    ])

    # 审查状态
    var review: Dictionary = detail.get("review", {})
    _add_detail_section("Review", [
        "Status: " + review.get("status", "unreviewed"),
    ])

    # 更新缩略图查看器
    _thumbnail_viewer.show_thumbnails(_selected_asset_id)

    # 更新分类查看器（异步从 Python Service 获取）
    _classification_inspector.show_classification(_selected_asset_id)

    # 更新分类编辑器
    _classification_editor.show_editor(_selected_asset_id)

    # 更新标注编辑器
    _annotation_editor.set_asset(_selected_asset_id, _bridge)

    # 更新版本历史
    _version_history.show_history(_selected_asset_id, _bridge)

    # 更新 3D 预览
    var source_path: String = detail.get("source", {}).get("relative_path", "")
    _preview_panel.load_asset(_selected_asset_id, source_path)

func _add_detail_section(title: String, lines: Array) -> void:
    var section_title := Label.new()
    section_title.text = title
    section_title.add_theme_font_size_override("font_size", 13)
    section_title.add_theme_color_override("font_color", Color(0.8, 0.8, 1.0))
    _detail_vbox.add_child(section_title)

    for line in lines:
        var line_label := Label.new()
        line_label.text = line
        line_label.add_theme_font_size_override("font_size", 11)
        _detail_vbox.add_child(line_label)

    _detail_vbox.add_child(HSeparator.new())

# ============================================================================
# Event Handlers
# ============================================================================

func _on_search_changed(_text: String) -> void:
    _refresh_asset_grid()

func _on_category_selected() -> void:
    _refresh_asset_grid()

func _on_library_selected(_idx: int) -> void:
    _refresh_asset_grid()

func _on_filter_changed(_value: Variant) -> void:
    _refresh_asset_grid()

func _on_classification_changed(asset_id: String) -> void:
    ## 分类编辑器提交成功后，刷新分类查看器
    _classification_inspector.show_classification(asset_id)

func _on_prev_page() -> void:
    if _current_page > 0:
        _current_page -= 1
        _render_grid_page()

func _on_next_page() -> void:
    var total_pages: int = max(1, ceili(float(_total_assets) / float(_page_size)))
    if _current_page < total_pages - 1:
        _current_page += 1
        _render_grid_page()
