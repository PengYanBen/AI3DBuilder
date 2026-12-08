@tool
class_name ClassificationEditor
extends ScrollContainer

## Phase 3 Task 7 — Classification Editor
## 允许用户修改资产分类（override 操作）。
## 数据来源：get_taxonomy 提供下拉选项，get_classification_detail 提供当前值。
## 写操作：通过 AssetRepositoryBridge.submit_override_async() 提交到 Python Service。

signal classification_changed(asset_id: String)

var _bridge: AssetRepositoryBridge
var _asset_id: String = ""
var _content_container: VBoxContainer
var _loading_label: Label
var _error_label: Label
var _state: String = "idle"  # idle / loading / ready / submitting / error
var _request_generation: int = 0  # 请求代次，用于异步竞态保护
var _submit_generation: int = 0  # 提交代次，用于提交回调竞态保护

# Taxonomy 数据
var _taxonomy_data: Dictionary = {}
var _categories: Array = []  # [{name, description, subcategories: [str]}]
var _roles: Array = []  # [{name, description, applicable_categories: [str]}]
var _facade_orientations: Array = []  # [str]

# 当前分类数据（从 get_classification_detail 获取）
var _current_classification: Dictionary = {}
var _current_version: String = ""

# 编辑器控件
var _category_dropdown: OptionButton
var _subcategory_dropdown: OptionButton
var _role_dropdown: OptionButton
var _facade_orientation_dropdown: OptionButton
var _tag_input: LineEdit
var _add_tag_button: Button
var _tag_list: VBoxContainer
var _notes_input: TextEdit
var _submit_button: Button
var _reset_button: Button
var _version_label: Label
var _conflict_label: Label

# 当前编辑的 tags
var _editing_tags: Array = []

# 加载状态追踪
var _taxonomy_loaded: bool = false
var _classification_loaded: bool = false

func _ready() -> void:
    _build_ui()

func _build_ui() -> void:
    # ScrollContainer 设置
    custom_minimum_size = Vector2(0, 200)
    size_flags_vertical = Control.SIZE_EXPAND_FILL

    _content_container = VBoxContainer.new()
    _content_container.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _content_container.add_theme_constant_override("separation", 8)
    add_child(_content_container)

    # Loading 状态
    _loading_label = Label.new()
    _loading_label.text = "Loading editor..."
    _loading_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
    _loading_label.add_theme_color_override("font_color", Color(0.6, 0.6, 0.6))
    _loading_label.visible = false
    _content_container.add_child(_loading_label)

    # Error 状态
    _error_label = Label.new()
    _error_label.text = ""
    _error_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
    _error_label.add_theme_color_override("font_color", Color(0.9, 0.3, 0.3))
    _error_label.visible = false
    _error_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    _content_container.add_child(_error_label)

    # === 分类编辑区 ===
    var edit_section := _create_section("Edit Classification")
    _content_container.add_child(edit_section)

    var edit_grid := GridContainer.new()
    edit_grid.columns = 2
    edit_grid.add_theme_constant_override("h_separation", 12)
    edit_grid.add_theme_constant_override("v_separation", 6)
    edit_section.add_child(edit_grid)

    # Category 下拉
    _category_dropdown = OptionButton.new()
    _category_dropdown.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _category_dropdown.item_selected.connect(_on_category_changed)
    _add_edit_row(edit_grid, "Category", _category_dropdown)

    # Subcategory 下拉
    _subcategory_dropdown = OptionButton.new()
    _subcategory_dropdown.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _add_edit_row(edit_grid, "Subcategory", _subcategory_dropdown)

    # Role 下拉
    _role_dropdown = OptionButton.new()
    _role_dropdown.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _add_edit_row(edit_grid, "Role", _role_dropdown)

    # Facade Orientation 下拉
    _facade_orientation_dropdown = OptionButton.new()
    _facade_orientation_dropdown.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _add_edit_row(edit_grid, "Facade Orientation", _facade_orientation_dropdown)

    # === Tags 编辑区 ===
    var tags_section := _create_section("Tags")
    _content_container.add_child(tags_section)

    var tag_input_box := HBoxContainer.new()
    tag_input_box.add_theme_constant_override("separation", 4)
    tags_section.add_child(tag_input_box)

    _tag_input = LineEdit.new()
    _tag_input.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _tag_input.placeholder_text = "Enter tag name..."
    _tag_input.text_submitted.connect(_on_tag_submitted)
    tag_input_box.add_child(_tag_input)

    _add_tag_button = Button.new()
    _add_tag_button.text = "Add"
    _add_tag_button.custom_minimum_size = Vector2(60, 0)
    _add_tag_button.pressed.connect(_on_add_tag_pressed)
    tag_input_box.add_child(_add_tag_button)

    _tag_list = VBoxContainer.new()
    _tag_list.add_theme_constant_override("separation", 2)
    tags_section.add_child(_tag_list)

    # === Notes 输入区 ===
    var notes_section := _create_section("Notes")
    _content_container.add_child(notes_section)

    _notes_input = TextEdit.new()
    _notes_input.custom_minimum_size = Vector2(0, 60)
    _notes_input.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _notes_input.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
    notes_section.add_child(_notes_input)

    # === 操作按钮区 ===
    var actions_section := _create_section("Actions")
    _content_container.add_child(actions_section)

    var button_box := HBoxContainer.new()
    button_box.add_theme_constant_override("separation", 8)
    actions_section.add_child(button_box)

    _submit_button = Button.new()
    _submit_button.text = "Submit Override"
    _submit_button.custom_minimum_size = Vector2(140, 0)
    _submit_button.add_theme_color_override("font_color", Color(0.3, 0.8, 0.3))
    _submit_button.pressed.connect(_on_submit_pressed)
    button_box.add_child(_submit_button)

    _reset_button = Button.new()
    _reset_button.text = "Reset"
    _reset_button.custom_minimum_size = Vector2(80, 0)
    _reset_button.add_theme_color_override("font_color", Color(0.8, 0.6, 0.3))
    _reset_button.pressed.connect(_on_reset_pressed)
    button_box.add_child(_reset_button)

    # Version 显示
    _version_label = Label.new()
    _version_label.text = "Version: —"
    _version_label.add_theme_font_size_override("font_size", 11)
    _version_label.add_theme_color_override("font_color", Color(0.5, 0.5, 0.5))
    actions_section.add_child(_version_label)

    # 冲突警告
    _conflict_label = Label.new()
    _conflict_label.text = ""
    _conflict_label.add_theme_font_size_override("font_size", 11)
    _conflict_label.add_theme_color_override("font_color", Color(0.9, 0.5, 0.3))
    _conflict_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    _conflict_label.visible = false
    actions_section.add_child(_conflict_label)

    # 初始状态
    _set_state("idle")

func _create_section(title: String) -> VBoxContainer:
    ## 创建一个带标题的区域
    var section := VBoxContainer.new()
    section.add_theme_constant_override("separation", 4)

    var title_label := Label.new()
    title_label.text = title
    title_label.add_theme_font_size_override("font_size", 12)
    title_label.add_theme_color_override("font_color", Color(0.7, 0.7, 0.8))
    section.add_child(title_label)

    return section

func _add_edit_row(grid: GridContainer, label_text: String, control: Control) -> void:
    ## 在 GridContainer 中添加一行（标签 + 控件）
    var label := Label.new()
    label.text = label_text
    label.add_theme_color_override("font_color", Color(0.6, 0.6, 0.6))
    grid.add_child(label)
    grid.add_child(control)

# ============================================================================
# 公开接口
# ============================================================================

func show_editor(asset_id: String) -> void:
    ## 显示编辑器，加载 taxonomy 和当前分类数据
    _asset_id = asset_id
    _request_generation += 1  # 递增代次，使旧的异步回调失效
    _submit_generation += 1  # 递增提交代次，使旧的提交回调失效
    _taxonomy_loaded = false
    _classification_loaded = false
    _current_classification = {}
    _current_version = ""
    _editing_tags = []
    _conflict_label.visible = false
    _notes_input.text = ""
    _set_state("loading")

    if _bridge == null:
        _bridge = AssetRepositoryBridge.new()

    # Taxonomy 是全局数据，可独立缓存，不需要代次保护
    _bridge.get_taxonomy_async(_on_taxonomy_loaded)

    # 分类详情需要代次保护，防止 A→B 切换时旧响应覆盖新显示
    var current_generation := _request_generation
    _bridge.get_classification_detail_async(
        asset_id,
        _on_classification_loaded.bind(current_generation)
    )

# ============================================================================
# 数据加载回调
# ============================================================================

func _on_taxonomy_loaded(response: Dictionary) -> void:
    ## Taxonomy 数据加载完成
    if response.get("status", "") != "ok":
        _set_state("error")
        _error_label.text = "Failed to load taxonomy: " + response.get("error_message", "Unknown error")
        return

    _taxonomy_data = response.get("data", {})
    _categories = _taxonomy_data.get("categories", [])
    _roles = _taxonomy_data.get("roles", [])
    _facade_orientations = _taxonomy_data.get("facade_orientations", [])
    _taxonomy_loaded = true

    _populate_dropdowns()

    if _classification_loaded:
        _set_initial_values()

    if _state == "loading":
        _set_state("ready")

func _on_classification_loaded(generation: int, response: Dictionary) -> void:
    ## 分类详情数据加载完成
    # 异步竞态保护：验证响应是否属于当前请求代次
    if generation != _request_generation:
        # 旧请求的响应，丢弃
        return

    if response.get("status", "") != "ok":
        _set_state("error")
        _error_label.text = "Failed to load classification: " + response.get("error_message", "Unknown error")
        return

    var data: Dictionary = response.get("data", {})
    _current_classification = data.get("current", {})
    _current_version = _current_classification.get("version", "")
    _classification_loaded = true

    if _taxonomy_loaded:
        _set_initial_values()

    if _state == "loading":
        _set_state("ready")

# ============================================================================
# 下拉菜单填充
# ============================================================================

func _populate_dropdowns() -> void:
    ## 填充所有下拉菜单的选项

    # Category
    _category_dropdown.clear()
    for cat in _categories:
        if cat is Dictionary:
            _category_dropdown.add_item(cat.get("name", ""))

    # Facade Orientation（不依赖 Category，可以立即填充）
    _facade_orientation_dropdown.clear()
    for fo in _facade_orientations:
        _facade_orientation_dropdown.add_item(str(fo))

    # Subcategory 和 Role 依赖 Category，在 _on_category_changed 中填充
    # 先设置一个默认 Category 来触发填充
    if _category_dropdown.item_count > 0:
        _update_subcategory_options(_category_dropdown.get_item_text(0))
        _update_role_options(_category_dropdown.get_item_text(0))

func _update_subcategory_options(category: String) -> void:
    ## 根据 Category 更新 Subcategory 下拉选项
    _subcategory_dropdown.clear()

    # 查找该 Category 的 subcategories
    var subcategories: Array = []
    for cat in _categories:
        if cat is Dictionary and cat.get("name", "") == category:
            subcategories = cat.get("subcategories", [])
            break

    # "other" category 允许 "unknown" subcategory
    if category == "other" and not subcategories.has("unknown"):
        _subcategory_dropdown.add_item("unknown")

    for sc in subcategories:
        _subcategory_dropdown.add_item(str(sc))

func _update_role_options(category: String) -> void:
    ## 根据 Category 更新 Role 下拉选项（过滤 applicable_categories）
    _role_dropdown.clear()

    # 添加 "none" 作为默认选项
    _role_dropdown.add_item("none")

    for role in _roles:
        if role is Dictionary:
            var role_name: String = role.get("name", "")
            var applicable: Array = role.get("applicable_categories", [])
            # 如果 applicable_categories 为空或包含当前 category，则添加
            if applicable.is_empty() or applicable.has(category):
                _role_dropdown.add_item(role_name)

# ============================================================================
# 初始值设置
# ============================================================================

func _set_initial_values() -> void:
    ## 根据当前分类数据设置下拉菜单和编辑器的初始值
    if _current_classification.is_empty():
        _version_label.text = "Version: —"
        return

    var category: String = _current_classification.get("category", "other")
    var subcategory: String = _current_classification.get("subcategory", "unknown")
    var role: String = _current_classification.get("role", "none")
    var facade_orientation: String = _current_classification.get("facade_orientation", "unknown")
    var tags: Array = _current_classification.get("tags", [])

    # 设置 Category 下拉
    _select_dropdown_item(_category_dropdown, category)
    # Category 变化会触发 _on_category_changed，更新 Subcategory 和 Role 选项

    # 设置 Subcategory 下拉（在 _on_category_changed 更新选项之后）
    _select_dropdown_item(_subcategory_dropdown, subcategory)

    # 设置 Role 下拉
    _select_dropdown_item(_role_dropdown, role)

    # 设置 Facade Orientation 下拉
    _select_dropdown_item(_facade_orientation_dropdown, facade_orientation)

    # 设置 Tags
    _editing_tags = tags.duplicate()
    _refresh_tag_list()

    # 设置 Version
    _version_label.text = "Version: " + _current_version

func _select_dropdown_item(dropdown: OptionButton, value: String) -> void:
    ## 在 OptionButton 中选中指定值的项；如果不存在，添加并选中
    for i in range(dropdown.item_count):
        if dropdown.get_item_text(i) == value:
            dropdown.select(i)
            return
    # 值不在选项中，添加并选中
    dropdown.add_item(value)
    dropdown.select(dropdown.item_count - 1)

# ============================================================================
# 事件处理
# ============================================================================

func _on_category_changed(index: int) -> void:
    ## Category 下拉变化时，更新 Subcategory 和 Role 选项
    var category: String = _category_dropdown.get_item_text(index)
    _update_subcategory_options(category)
    _update_role_options(category)

func _on_tag_submitted(text: String) -> void:
    ## LineEdit 中按回车提交 tag
    _add_tag(text)

func _on_add_tag_pressed() -> void:
    ## 点击 Add 按钮
    _add_tag(_tag_input.text)

func _add_tag(tag_name: String) -> void:
    ## 添加一个 tag
    tag_name = tag_name.strip_edges()
    if tag_name.is_empty():
        return
    if _editing_tags.has(tag_name):
        return
    _editing_tags.append(tag_name)
    _tag_input.text = ""
    _refresh_tag_list()

func _remove_tag(tag_name: String) -> void:
    ## 删除一个 tag
    _editing_tags.erase(tag_name)
    _refresh_tag_list()

func _refresh_tag_list() -> void:
    ## 刷新 tag 列表显示
    for child in _tag_list.get_children():
        child.queue_free()

    if _editing_tags.is_empty():
        var no_tags := Label.new()
        no_tags.text = "No tags"
        no_tags.add_theme_color_override("font_color", Color(0.5, 0.5, 0.5))
        no_tags.add_theme_font_size_override("font_size", 11)
        _tag_list.add_child(no_tags)
        return

    for tag in _editing_tags:
        var tag_row := HBoxContainer.new()
        tag_row.add_theme_constant_override("separation", 4)

        var tag_label := Label.new()
        tag_label.text = " " + str(tag) + " "
        tag_label.add_theme_font_size_override("font_size", 11)
        tag_label.add_theme_color_override("font_color", Color(0.6, 0.8, 0.6))
        tag_label.add_theme_color_override("font_outline_color", Color(0.2, 0.4, 0.2))
        tag_label.add_theme_constant_override("outline_size", 1)
        tag_row.add_child(tag_label)

        var remove_button := Button.new()
        remove_button.text = "×"
        remove_button.custom_minimum_size = Vector2(20, 0)
        remove_button.add_theme_font_size_override("font_size", 10)
        remove_button.add_theme_color_override("font_color", Color(0.8, 0.3, 0.3))
        remove_button.pressed.connect(_remove_tag.bind(str(tag)))
        tag_row.add_child(remove_button)

        _tag_list.add_child(tag_row)

func _on_submit_pressed() -> void:
    ## 提交人工分类覆盖
    if _asset_id.is_empty():
        return

    _set_state("submitting")
    _conflict_label.visible = false
    _submit_button.disabled = true

    var category: String = _category_dropdown.get_item_text(_category_dropdown.selected)
    var subcategory: String = _subcategory_dropdown.get_item_text(_subcategory_dropdown.selected)
    var role: String = _role_dropdown.get_item_text(_role_dropdown.selected)
    var facade_orientation: String = _facade_orientation_dropdown.get_item_text(_facade_orientation_dropdown.selected)
    var notes: String = _notes_input.text

    # 提交代次保护：切换资产后旧提交回调不能污染新资产界面
    _submit_generation += 1
    var current_submit_gen := _submit_generation
    var submit_asset_id := _asset_id

    _bridge.submit_override_async(
        _asset_id,
        category,
        subcategory,
        role,
        facade_orientation,
        _editing_tags,
        notes,
        _current_version,
        _on_override_result.bind(current_submit_gen, submit_asset_id)
    )

func _on_reset_pressed() -> void:
    ## 重置到当前分类值
    _set_initial_values()
    _notes_input.text = ""
    _conflict_label.visible = false

func _on_override_result(submit_gen: int, submit_asset_id: String, response: Dictionary) -> void:
    ## submit_override 结果回调
    # 异步竞态保护：验证提交代次和资产 ID 是否匹配
    if submit_gen != _submit_generation or submit_asset_id != _asset_id:
        # 旧提交的响应（用户已切换资产），丢弃
        return

    _submit_button.disabled = false

    if response.get("status", "") == "ok":
        # 成功：更新当前分类和版本
        var data: Dictionary = response.get("data", {})
        _current_classification = data.get("current", {})
        _current_version = _current_classification.get("version", "")
        _version_label.text = "Version: " + _current_version
        _conflict_label.visible = false
        _set_state("ready")
        classification_changed.emit(_asset_id)
        return

    var error_code: String = response.get("error_code", "")

    if error_code == "CONFLICT":
        # 并发冲突：显示警告，更新当前分类数据
        _conflict_label.text = "⚠ Data has been modified by another user. Values updated to latest."
        _conflict_label.visible = true

        var error_details: Dictionary = response.get("error_details", {})
        var new_current: Dictionary = error_details.get("current", {})
        if not new_current.is_empty():
            _current_classification = new_current
            _current_version = _current_classification.get("version", "")
            _version_label.text = "Version: " + _current_version
            _set_initial_values()
        _set_state("ready")
        return

    # 其他错误
    _set_state("error")
    var error_msg: String = response.get("error_message", "Unknown error")
    _error_label.text = "Submit failed: " + error_msg

# ============================================================================
# 状态管理
# ============================================================================

func _set_state(new_state: String) -> void:
    ## 设置 UI 状态
    _state = new_state

    _loading_label.visible = (new_state == "loading" or new_state == "submitting")
    if new_state == "submitting":
        _loading_label.text = "Submitting..."
    elif new_state == "loading":
        _loading_label.text = "Loading editor..."
    _error_label.visible = (new_state == "error")

    # 在 loading 和 error 状态下隐藏编辑内容
    var show_content := (new_state == "ready" or new_state == "submitting")
    for i in range(_content_container.get_child_count()):
        var child := _content_container.get_child(i)
        if child == _loading_label or child == _error_label:
            continue
        child.visible = show_content
