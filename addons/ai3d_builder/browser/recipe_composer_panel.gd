@tool
class_name RecipeComposerPanel
extends Control

## Phase 5 — Recipe Composer Panel with 3D Preview
## 选择 Recipe → 调用 Python Composer → 显示组合结果 → 3D 预览

signal recipe_composed(result: Dictionary)

# Library ID → source directory mapping
const LIBRARY_PATHS: Dictionary = {
    "glTF (Godot)": "res://data/source/Downtown City MegaKit[Standard]/Exports/glTF (Godot)/"
}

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

# 右侧面板（Recipe Info + 3D Preview）
var _right_panel: PanelContainer
var _right_vsplit: VSplitContainer
var _info_label: Label
var _preview_container: SubViewportContainer
var _preview_viewport: SubViewport
var _preview_scene: Node3D
var _preview_camera: Camera3D
var _preview_light: DirectionalLight3D
var _preview_env: WorldEnvironment
var _preview_error_label: Label

# 3D Preview 状态
var _preview_models: Array[Node3D] = []
var _preview_connectors: Array[Node3D] = []
var _is_dragging: bool = false
var _drag_last_pos: Vector2 = Vector2.ZERO
var _camera_yaw: float = -0.6
var _camera_pitch: float = -0.4
var _camera_distance: float = 10.0
var _camera_target: Vector3 = Vector3.ZERO

# 状态
var _selected_recipe_id: String = ""
var _is_composing: bool = false
var _manifest_cache: Dictionary = {}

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
# Right Panel — Recipe Info + 3D Preview
# ============================================================================

func _build_right_panel() -> void:
    _right_panel = PanelContainer.new()
    _right_panel.custom_minimum_size = Vector2(300, 0)
    _hsplit.add_child(_right_panel)

    _right_vsplit = VSplitContainer.new()
    _right_vsplit.size_flags_vertical = Control.SIZE_EXPAND_FILL
    _right_panel.add_child(_right_vsplit)

    # 上半：Recipe Info
    var info_panel := PanelContainer.new()
    _right_vsplit.add_child(info_panel)

    var info_vbox := VBoxContainer.new()
    info_panel.add_child(info_vbox)

    var info_title := Label.new()
    info_title.text = "Recipe Info"
    info_title.add_theme_font_size_override("font_size", 14)
    info_vbox.add_child(info_title)

    _info_label = Label.new()
    _info_label.text = "No recipe selected"
    _info_label.size_flags_vertical = Control.SIZE_EXPAND_FILL
    _info_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    info_vbox.add_child(_info_label)

    # 下半：3D Preview
    var preview_panel := PanelContainer.new()
    preview_panel.size_flags_vertical = Control.SIZE_EXPAND_FILL
    _right_vsplit.add_child(preview_panel)

    var preview_vbox := VBoxContainer.new()
    preview_panel.add_child(preview_vbox)

    var preview_title := Label.new()
    preview_title.text = "3D Preview"
    preview_title.add_theme_font_size_override("font_size", 14)
    preview_vbox.add_child(preview_title)

    # SubViewportContainer for 3D rendering
    _preview_container = SubViewportContainer.new()
    _preview_container.size_flags_vertical = Control.SIZE_EXPAND_FILL
    _preview_container.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _preview_container.stretch = true
    preview_vbox.add_child(_preview_container)

    _preview_viewport = SubViewport.new()
    _preview_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
    _preview_viewport.size = Vector2i(300, 300)
    _preview_container.add_child(_preview_viewport)

    # 3D Scene
    _preview_scene = Node3D.new()
    _preview_viewport.add_child(_preview_scene)

    # Camera
    _preview_camera = Camera3D.new()
    _preview_camera.current = true
    _preview_camera.fov = 50.0
    _preview_scene.add_child(_preview_camera)

    # Light
    _preview_light = DirectionalLight3D.new()
    _preview_light.rotation_degrees = Vector3(-45, 30, 0)
    _preview_light.light_energy = 1.2
    _preview_scene.add_child(_preview_light)

    # Environment
    var env := Environment.new()
    env.background_mode = Environment.BG_COLOR
    env.background_color = Color(0.15, 0.15, 0.18)
    env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    env.ambient_light_color = Color(0.3, 0.3, 0.35)
    env.ambient_light_energy = 0.5
    _preview_env = WorldEnvironment.new()
    _preview_env.environment = env
    _preview_scene.add_child(_preview_env)

    # Error label (overlay on 3D preview)
    _preview_error_label = Label.new()
    _preview_error_label.text = ""
    _preview_error_label.add_theme_color_override("font_color", Color(0.9, 0.3, 0.3))
    _preview_error_label.add_theme_font_size_override("font_size", 11)
    _preview_error_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    _preview_error_label.visible = false
    preview_vbox.add_child(_preview_error_label)

    # Set initial camera position
    _update_camera_transform()

    _right_vsplit.split_offset = 120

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
    _clear_preview()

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
    _load_3d_preview(data)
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

# ============================================================================
# 3D Preview — Model Loading
# ============================================================================

func _load_3d_preview(data: Dictionary) -> void:
    _clear_preview()
    _preview_error_label.visible = false

    var placements: Array = data.get("placements", [])
    if placements.is_empty():
        _preview_error_label.text = "No placements to preview"
        _preview_error_label.visible = true
        return

    var loaded_count: int = 0
    var failed_count: int = 0

    for p in placements:
        var asset_id: String = p.get("asset_id", "")
        var module_id: String = p.get("module_id", "")
        var position: Array = p.get("position", [0.0, 0.0, 0.0])
        var rotation: Array = p.get("rotation", [0.0, 0.0, 0.0])
        var scale_arr: Array = p.get("scale", [1.0, 1.0, 1.0])

        # Get model path from Manifest
        var manifest: Dictionary = _get_manifest(asset_id)
        if manifest.is_empty():
            _add_preview_error("Asset not found: " + asset_id)
            failed_count += 1
            continue

        var model_path: String = _get_model_path(manifest)
        if model_path.is_empty():
            _add_preview_error("Model path not found for: " + asset_id)
            failed_count += 1
            continue

        # Load GLTF model
        var model_node: Node3D = _load_gltf_model(model_path)
        if model_node == null:
            _add_preview_error("Failed to load model: " + model_path)
            failed_count += 1
            continue

        # Apply Transform
        model_node.name = module_id
        model_node.position = Vector3(position[0], position[1], position[2])
        model_node.rotation_degrees = Vector3(rotation[0], rotation[1], rotation[2])
        model_node.scale = Vector3(scale_arr[0], scale_arr[1], scale_arr[2])

        _preview_scene.add_child(model_node)
        _preview_models.append(model_node)
        loaded_count += 1

    # Visualize connections
    var connections: Array = data.get("connections", [])
    for c in connections:
        if c.get("status", "") == "connected":
            _visualize_connection(c)

    # Auto-adjust camera to fit all models
    if loaded_count > 0:
        _auto_adjust_camera()
        _status_label.text += " | 3D Preview: %d loaded, %d failed" % [loaded_count, failed_count]
    else:
        _preview_error_label.text = "All models failed to load (%d)" % failed_count
        _preview_error_label.visible = true

func _get_manifest(asset_id: String) -> Dictionary:
    # Check cache first
    if _manifest_cache.has(asset_id):
        return _manifest_cache[asset_id]

    # Load from file
    var manifest_path: String = "res://data/manifests/" + asset_id + ".json"
    if not FileAccess.file_exists(manifest_path):
        return {}

    var file := FileAccess.open(manifest_path, FileAccess.READ)
    if file == null:
        return {}
    var json_text: String = file.get_as_text()
    file.close()

    var json := JSON.new()
    var err := json.parse(json_text)
    if err != OK:
        return {}
    var data := json.data as Dictionary
    if data == null:
        return {}

    _manifest_cache[asset_id] = data
    return data

func _get_model_path(manifest: Dictionary) -> String:
    var source: Dictionary = manifest.get("source", {})
    var library_id: String = source.get("library_id", "")
    var relative_path: String = source.get("relative_path", "")

    if library_id.is_empty() or relative_path.is_empty():
        return ""

    var base_path: String = LIBRARY_PATHS.get(library_id, "")
    if base_path.is_empty():
        return ""

    return base_path + relative_path

func _load_gltf_model(path: String) -> Node3D:
    if not FileAccess.file_exists(path):
        push_warning("Model file not found: " + path)
        return null

    var gltf_document := GLTFDocument.new()
    var gltf_state := GLTFState.new()
    var err := gltf_document.append_from_file(path, gltf_state)
    if err != OK:
        push_warning("Failed to parse GLTF: " + path + " (error: " + str(err) + ")")
        return null

    var node: Node3D = gltf_document.generate_scene(gltf_state)
    if node == null:
        push_warning("Failed to generate scene from GLTF: " + path)
        return null

    return node

func _add_preview_error(msg: String) -> void:
    _preview_error_label.text += msg + "\n"
    _preview_error_label.visible = true

# ============================================================================
# 3D Preview — Connector Visualization
# ============================================================================

func _visualize_connection(connection: Dictionary) -> void:
    var source_module_id: String = connection.get("source_module_id", "")
    var target_module_id: String = connection.get("target_module_id", "")

    var source_node: Node3D = _find_model_by_name(source_module_id)
    var target_node: Node3D = _find_model_by_name(target_module_id)

    if source_node == null or target_node == null:
        return

    # Create a line between the two modules using MeshInstance3D
    var line_mesh := ImmediateMesh.new()
    var line_instance := MeshInstance3D.new()
    line_instance.mesh = line_mesh
    line_instance.name = "conn_" + source_module_id + "_" + target_module_id

    # Draw a green line from source to target
    line_mesh.surface_begin(Mesh.PRIMITIVE_LINES)
    line_mesh.surface_set_color(Color(0.3, 0.9, 0.3))
    line_mesh.surface_add_vertex(source_node.position)
    line_mesh.surface_add_vertex(target_node.position)
    line_mesh.surface_end()

    _preview_scene.add_child(line_instance)
    _preview_connectors.append(line_instance)

    # Add small spheres at connection points
    _add_connection_marker(source_node.position, Color(0.3, 0.9, 0.3))
    _add_connection_marker(target_node.position, Color(0.3, 0.9, 0.3))

func _add_connection_marker(pos: Vector3, color: Color) -> void:
    var sphere := SphereMesh.new()
    sphere.radius = 0.1
    sphere.height = 0.2
    var marker := MeshInstance3D.new()
    marker.mesh = sphere
    marker.position = pos
    var mat := StandardMaterial3D.new()
    mat.albedo_color = color
    mat.emission_enabled = true
    mat.emission = color
    mat.emission_energy_multiplier = 0.5
    marker.material_override = mat
    _preview_scene.add_child(marker)
    _preview_connectors.append(marker)

func _find_model_by_name(name: String) -> Node3D:
    for model in _preview_models:
        if model.name == name:
            return model
    return null

# ============================================================================
# 3D Preview — Camera Control
# ============================================================================

func _update_camera_transform() -> void:
    var target_pos: Vector3 = _camera_target
    var offset := Vector3.ZERO
    offset.x = sin(_camera_yaw) * cos(_camera_pitch) * _camera_distance
    offset.y = sin(_camera_pitch) * _camera_distance
    offset.z = cos(_camera_yaw) * cos(_camera_pitch) * _camera_distance
    _preview_camera.position = target_pos + offset
    _preview_camera.look_at(target_pos)

func _auto_adjust_camera() -> void:
    if _preview_models.is_empty():
        return

    # Calculate combined bounds of all models
    var bounds_min := Vector3(INF, INF, INF)
    var bounds_max := Vector3(-INF, -INF, -INF)

    for model in _preview_models:
        var aabb: AABB = model.get_aabb()
        if aabb.size == Vector3.ZERO:
            continue
        var world_aabb: AABB = AABB(
            model.position + aabb.position,
            aabb.size
        )
        bounds_min.x = min(bounds_min.x, world_aabb.position.x)
        bounds_min.y = min(bounds_min.y, world_aabb.position.y)
        bounds_min.z = min(bounds_min.z, world_aabb.position.z)
        bounds_max.x = max(bounds_max.x, world_aabb.position.x + world_aabb.size.x)
        bounds_max.y = max(bounds_max.y, world_aabb.position.y + world_aabb.size.y)
        bounds_max.z = max(bounds_max.z, world_aabb.position.z + world_aabb.size.z)

    if bounds_min.x == INF:
        # No valid bounds found, use default
        _camera_target = Vector3.ZERO
        _camera_distance = 10.0
    else:
        _camera_target = (bounds_min + bounds_max) * 0.5
        var size_vec: Vector3 = bounds_max - bounds_min
        var max_dim: float = max(size_vec.x, max(size_vec.y, size_vec.z))
        _camera_distance = max_dim * 1.5 + 2.0

    _update_camera_transform()

# ============================================================================
# 3D Preview — Mouse Interaction
# ============================================================================

func _gui_input(event: InputEvent) -> void:
    if event is InputEventMouseButton:
        if event.button_index == MOUSE_BUTTON_LEFT:
            if event.pressed:
                _is_dragging = true
                _drag_last_pos = event.position
            else:
                _is_dragging = false
        elif event.button_index == MOUSE_BUTTON_WHEEL_UP:
            _camera_distance = max(_camera_distance - 0.5, 1.0)
            _update_camera_transform()
            accept_event()
        elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
            _camera_distance += 0.5
            _update_camera_transform()
            accept_event()

    if event is InputEventMouseMotion and _is_dragging:
        var delta: Vector2 = event.position - _drag_last_pos
        _camera_yaw -= delta.x * 0.01
        _camera_pitch = clamp(_camera_pitch - delta.y * 0.01, -1.5, 1.5)
        _drag_last_pos = event.position
        _update_camera_transform()
        accept_event()

# ============================================================================
# 3D Preview — Cleanup
# ============================================================================

func _clear_preview() -> void:
    for model in _preview_models:
        if is_instance_valid(model):
            model.queue_free()
    _preview_models.clear()

    for connector in _preview_connectors:
        if is_instance_valid(connector):
            connector.queue_free()
    _preview_connectors.clear()

    _preview_error_label.text = ""
    _preview_error_label.visible = false
