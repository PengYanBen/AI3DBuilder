@tool
class_name RecipeComposerPanel
extends Control

## Phase 5 — Recipe Composer Panel
## 最小可用 Recipe Preview：选择 Recipe → 调用 Python Composer → 显示组合结果

signal recipe_composed(result: Dictionary)

var _bridge: RecipeComposerBridge
var _hsplit: HSplitContainer

# 左侧面板
var _left_panel: PanelContainer
var _recipe_list: ItemList
var _refresh_btn: Button
var _compose_btn: Button

# 中间面板
var _center_panel: PanelContainer
var _result_tabs: TabContainer
var _placements_tree: Tree
var _connections_tree: Tree
var _issues_list: ItemList
var _status_label: Label

# 右侧面板
var _right_panel: PanelContainer
var _info_label: Label

# 状态
var _selected_recipe_id: String = ""
var _is_composing: bool = false

func _ready() -> void:
    _bridge = RecipeComposerBridge.new()
    _build_ui()
    _refresh_recipe_list()

func _build_ui() -> void:
    _hsplit = HSplitContainer.new()
    _hsplit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _hsplit.size_flags_vertical = Control.SIZE_EXPAND_FILL
    add_child(_hsplit)

    _build_left_panel()
    _build_center_panel()
    _build_right_panel()

    _hsplit.split_offset = 280

# ============================================================================
# Left Panel — Recipe List
# ============================================================================

func _build_left_panel() -> void:
    _left_panel = PanelContainer.new()
    _left_panel.custom_minimum_size = Vector2(250, 0)
    _hsplit.add_child(_left_panel)

    var vbox := VBoxContainer.new()
    _left_panel.add_child(vbox)

    var title := Label.new()
    title.text = "Recipes"
    title.add_theme_font_size_override("font_size", 14)
    vbox.add_child(title)

    _recipe_list = ItemList.new()
    _recipe_list.size_flags_vertical = Control.SIZE_EXPAND_FILL
    _recipe_list.item_selected.connect(_on_recipe_selected)
    vbox.add_child(_recipe_list)

    var btn_row := HBoxContainer.new()
    vbox.add_child(btn_row)

    _refresh_btn = Button.new()
    _refresh_btn.text = "Refresh"
    _refresh_btn.pressed.connect(_refresh_recipe_list)
    btn_row.add_child(_refresh_btn)

    _compose_btn = Button.new()
    _compose_btn.text = "Compose"
    _compose_btn.disabled = true
    _compose_btn.pressed.connect(_on_compose_pressed)
    btn_row.add_child(_compose_btn)

# ============================================================================
# Center Panel — Composition Result
# ============================================================================

func _build_center_panel() -> void:
    _center_panel = PanelContainer.new()
    _center_panel.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _hsplit.add_child(_center_panel)

    var vbox := VBoxContainer.new()
    _center_panel.add_child(vbox)

    _status_label = Label.new()
    _status_label.text = "Select a recipe and click Compose"
    _status_label.add_theme_font_size_override("font_size", 13)
    vbox.add_child(_status_label)

    _result_tabs = TabContainer.new()
    _result_tabs.size_flags_vertical = Control.SIZE_EXPAND_FILL
    vbox.add_child(_result_tabs)

    # Tab 1: Placements
    var placements_tab := VBoxContainer.new()
    placements_tab.name = "Placements"
    _result_tabs.add_child(placements_tab)

    _placements_tree = Tree.new()
    _placements_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
    _placements_tree.columns = 4
    _placements_tree.set_column_title(0, "Module")
    _placements_tree.set_column_title(1, "Asset")
    _placements_tree.set_column_title(2, "Position")
    _placements_tree.set_column_title(3, "Role")
    _placements_tree.set_column_titles_visible(true)
    placements_tab.add_child(_placements_tree)

    # Tab 2: Connections
    var connections_tab := VBoxContainer.new()
    connections_tab.name = "Connections"
    _result_tabs.add_child(connections_tab)

    _connections_tree = Tree.new()
    _connections_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
    _connections_tree.columns = 5
    _connections_tree.set_column_title(0, "Source")
    _connections_tree.set_column_title(1, "Target")
    _connections_tree.set_column_title(2, "S.Conn")
    _connections_tree.set_column_title(3, "T.Conn")
    _connections_tree.set_column_title(4, "Status")
    _connections_tree.set_column_titles_visible(true)
    connections_tab.add_child(_connections_tree)

    # Tab 3: Issues
    var issues_tab := VBoxContainer.new()
    issues_tab.name = "Issues"
    _result_tabs.add_child(issues_tab)

    _issues_list = ItemList.new()
    _issues_list.size_flags_vertical = Control.SIZE_EXPAND_FILL
    issues_tab.add_child(_issues_list)

# ============================================================================
# Right Panel — Info / 3D Preview Placeholder
# ============================================================================

func _build_right_panel() -> void:
    _right_panel = PanelContainer.new()
    _right_panel.custom_minimum_size = Vector2(300, 0)
    _hsplit.add_child(_right_panel)

    var vbox := VBoxContainer.new()
    _right_panel.add_child(vbox)

    var title := Label.new()
    title.text = "Recipe Info"
    title.add_theme_font_size_override("font_size", 14)
    vbox.add_child(title)

    _info_label = Label.new()
    _info_label.text = "No recipe selected"
    _info_label.size_flags_vertical = Control.SIZE_EXPAND_FILL
    _info_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    vbox.add_child(_info_label)

    var preview_note := Label.new()
    preview_note.text = "\n3D Preview:\nLoad assets into the scene\nfrom the Placements tab."
    preview_note.add_theme_color_override("font_color", Color(0.6, 0.6, 0.6))
    preview_note.add_theme_font_size_override("font_size", 11)
    vbox.add_child(preview_note)

# ============================================================================
# Recipe List
# ============================================================================

func _refresh_recipe_list() -> void:
    _recipe_list.clear()
    _selected_recipe_id = ""
    _compose_btn.disabled = true
    _info_label.text = "Loading recipes..."

    _bridge.list_recipes_async(_on_list_recipes_response)

func _on_list_recipes_response(response: Dictionary) -> void:
    if response.get("status", "") != "ok":
        _info_label.text = "Error: " + response.get("error_message", "Unknown")
        return

    var recipes: Array = response.get("data", {}).get("recipes", [])
    if recipes.is_empty():
        _info_label.text = "No recipes found in data/recipes/"
        return

    for i in range(recipes.size()):
        var recipe: Dictionary = recipes[i]
        var display_text: String = recipe.get("display_name", recipe.get("recipe_id", ""))
        var category: String = recipe.get("category", "")
        if not category.is_empty():
            display_text += " [" + category + "]"
        _recipe_list.add_item(display_text)
        _recipe_list.set_item_metadata(i, recipe)

    _info_label.text = "Found %d recipes. Select one to compose." % recipes.size()

func _on_recipe_selected(idx: int) -> void:
    var recipe: Dictionary = _recipe_list.get_item_metadata(idx)
    _selected_recipe_id = recipe.get("recipe_id", "")
    _compose_btn.disabled = _selected_recipe_id.is_empty()

    var info_text: String = "Recipe: " + recipe.get("display_name", "") + "\n"
    info_text += "ID: " + _selected_recipe_id + "\n"
    info_text += "Category: " + recipe.get("category", "") + "\n"
    info_text += "Modules: " + str(recipe.get("module_count", 0)) + "\n"
    info_text += "File: " + recipe.get("file_name", "")
    _info_label.text = info_text

# ============================================================================
# Compose
# ============================================================================

func _on_compose_pressed() -> void:
    if _selected_recipe_id.is_empty() or _is_composing:
        return

    _is_composing = true
    _compose_btn.disabled = true
    _status_label.text = "Composing recipe '" + _selected_recipe_id + "'..."

    # 清空旧结果
    _placements_tree.clear()
    _connections_tree.clear()
    _issues_list.clear()

    _bridge.compose_async(_selected_recipe_id, _on_compose_response)

func _on_compose_response(response: Dictionary) -> void:
    _is_composing = false
    _compose_btn.disabled = false

    if response.get("status", "") != "ok":
        _status_label.text = "Error: " + response.get("error_message", "Unknown")
        _issues_list.add_item("ERROR: " + response.get("error_message", "Unknown"))
        return

    var data: Dictionary = response.get("data", {})
    _display_composition_result(data)
    recipe_composed.emit(data)

func _display_composition_result(data: Dictionary) -> void:
    var status: String = data.get("status", "unknown")
    var stats: Dictionary = data.get("statistics", {})

    _status_label.text = "Status: " + status
    if not stats.is_empty():
        _status_label.text += " | Placed: " + str(stats.get("placed_modules", 0))
        _status_label.text += " | Connected: " + str(stats.get("connected", 0))
        _status_label.text += " | Failed: " + str(stats.get("failed", 0))

    # Placements
    _placements_tree.clear()
    var placements: Array = data.get("placements", [])
    var p_root := _placements_tree.create_item()
    for p in placements:
        var item := _placements_tree.create_item(p_root)
        item.set_text(0, p.get("module_id", ""))
        item.set_text(1, p.get("asset_id", "").substr(0, 16) + "...")
        var pos: Array = p.get("position", [0, 0, 0])
        item.set_text(2, "(%.1f, %.1f, %.1f)" % [pos[0], pos[1], pos[2]])
        item.set_text(3, p.get("role", ""))

    # Connections
    _connections_tree.clear()
    var connections: Array = data.get("connections", [])
    var c_root := _connections_tree.create_item()
    for c in connections:
        var item := _connections_tree.create_item(c_root)
        item.set_text(0, c.get("source_module_id", ""))
        item.set_text(1, c.get("target_module_id", ""))
        item.set_text(2, c.get("source_connector_id", ""))
        item.set_text(3, c.get("target_connector_id", ""))
        item.set_text(4, c.get("status", ""))

    # Issues
    _issues_list.clear()
    var issues: Array = data.get("issues", [])
    for issue in issues:
        var severity: String = issue.get("severity", "")
        var code: String = issue.get("code", "")
        var message: String = issue.get("message", "")
        var module_id: String = issue.get("module_id", "")
        var text: String = severity.to_upper() + " [" + code + "]"
        if not module_id.is_empty():
            text += " (" + module_id + ")"
        text += ": " + message
        _issues_list.add_item(text)

    if issues.is_empty() and status == "success":
        _issues_list.add_item("No issues — composition successful!")
