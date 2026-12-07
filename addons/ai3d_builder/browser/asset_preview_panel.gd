@tool
class_name AssetPreviewPanel
extends VBoxContainer

## Phase 2B — 3D 预览面板
## 使用 SubViewport + Camera3D + DirectionalLight3D 预览资产
## 支持旋转、缩放、适配视图

var _sub_viewport: SubViewport
var _camera: Camera3D
var _light: DirectionalLight3D
var _world_root: Node3D
var _loaded_scene: Node = null
var _asset_id: String = ""

var _rotate_btn: Button
var _fit_btn: Button
var _zoom_in_btn: Button
var _zoom_out_btn: Button
var _is_rotating: bool = false
var _placeholder_label: Label = null

func _ready() -> void:
    _build_ui()

func _build_ui() -> void:
    var title := Label.new()
    title.text = "3D Preview"
    title.add_theme_font_size_override("font_size", 13)
    title.add_theme_color_override("font_color", Color(0.8, 0.8, 1.0))
    add_child(title)

    # 工具栏
    var toolbar := HBoxContainer.new()
    add_child(toolbar)

    _rotate_btn = Button.new()
    _rotate_btn.text = "Rotate"
    _rotate_btn.toggle_mode = true
    _rotate_btn.toggled.connect(_on_rotate_toggled)
    toolbar.add_child(_rotate_btn)

    _fit_btn = Button.new()
    _fit_btn.text = "Fit"
    _fit_btn.pressed.connect(_on_fit_pressed)
    toolbar.add_child(_fit_btn)

    _zoom_in_btn = Button.new()
    _zoom_in_btn.text = "Zoom +"
    _zoom_in_btn.pressed.connect(_on_zoom_in)
    toolbar.add_child(_zoom_in_btn)

    _zoom_out_btn = Button.new()
    _zoom_out_btn.text = "Zoom -"
    _zoom_out_btn.pressed.connect(_on_zoom_out)
    toolbar.add_child(_zoom_out_btn)

    # SubViewport
    _sub_viewport = SubViewport.new()
    _sub_viewport.size = Vector2(300, 200)
    _sub_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
    _sub_viewport.transparent_bg = true
    add_child(_sub_viewport)

    # 3D 场景
    _world_root = Node3D.new()
    _sub_viewport.add_child(_world_root)

    _camera = Camera3D.new()
    _camera.position = Vector3(3, 3, 3)
    _sub_viewport.add_child(_camera)
    _camera.look_at(Vector3.ZERO)

    _light = DirectionalLight3D.new()
    _light.position = Vector3(5, 5, 5)
    _light.light_energy = 1.0
    _sub_viewport.add_child(_light)
    _light.look_at(Vector3.ZERO)

    # 环境光
    var env_light := DirectionalLight3D.new()
    env_light.position = Vector3(-5, -3, -5)
    env_light.light_energy = 0.3
    env_light.light_color = Color(0.5, 0.5, 0.8)
    _sub_viewport.add_child(env_light)
    env_light.look_at(Vector3.ZERO)

func load_asset(asset_id: String, source_relative_path: String) -> void:
    _asset_id = asset_id

    # 清除已加载的场景
    if _loaded_scene != null:
        _loaded_scene.queue_free()
        _loaded_scene = null

    # 尝试加载 GLB/GLTF 资源
    # source_relative_path 是相对于 library 的路径
    # 我们需要找到实际的文件路径
    var bridge := AssetRepositoryBridge.new()
    var detail := bridge.get_asset_detail(asset_id)
    if detail.is_empty():
        return

    var library_id: String = detail.get("source", {}).get("library_id", "")
    var full_path: String = _find_source_file(library_id, source_relative_path)
    if full_path.is_empty():
        return

    # 加载 GLB/GLTF — 使用 GLTFDocument 运行时加载（不依赖 Godot 导入）
    var loaded_node: Node3D = null
    if full_path.ends_with(".glb") or full_path.ends_with(".gltf"):
        var doc := GLTFDocument.new()
        var state := GLTFState.new()
        var err := doc.append_from_file(full_path, state)
        if err == OK:
            loaded_node = doc.generate_scene(state)

    if loaded_node != null:
        _loaded_scene = loaded_node
        _world_root.add_child(_loaded_scene)
        _fit_to_view()
        if _placeholder_label != null:
            _placeholder_label.visible = false
    else:
        # 无法加载，显示占位
        _show_placeholder()

func _find_source_file(library_id: String, relative_path: String) -> String:
    ## 在 data/source 目录下查找源文件
    var source_dir := ProjectSettings.globalize_path("res://data/source")

    # 尝试在各个子目录中查找
    var search_paths := [
        source_dir + "/" + library_id + "/" + relative_path,
        source_dir + "/" + relative_path,
        source_dir + "/Downtown City MegaKit[Standard]/" + relative_path,
    ]

    for path in search_paths:
        if FileAccess.file_exists(path):
            return path

    # 递归搜索
    var dir := DirAccess.open(source_dir)
    if dir != null:
        return _recursive_find(dir, relative_path, source_dir)
    return ""

func _recursive_find(dir: DirAccess, target_name: String, base_path: String) -> String:
    dir.list_dir_begin()
    var file_name := dir.get_next()
    while file_name != "":
        if dir.current_is_dir() and not file_name.begins_with("."):
            var sub_dir := DirAccess.open(base_path + "/" + file_name)
            if sub_dir != null:
                var result := _recursive_find(sub_dir, target_name, base_path + "/" + file_name)
                if not result.is_empty():
                    dir.list_dir_end()
                    return result
        elif file_name == target_name:
            dir.list_dir_end()
            return base_path + "/" + file_name
        file_name = dir.get_next()
    dir.list_dir_end()
    return ""

func _show_placeholder() -> void:
    if _placeholder_label == null:
        _placeholder_label = Label.new()
        _placeholder_label.text = "[3D Preview Unavailable]"
        _placeholder_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
        _placeholder_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
        _placeholder_label.custom_minimum_size = Vector2(300, 200)
        _sub_viewport.add_child(_placeholder_label)
    _placeholder_label.visible = true

func _fit_to_view() -> void:
    ## 适配模型到视图
    if _loaded_scene == null:
        return

    # 计算 AABB（AABB 是值类型，必须通过返回值获取）
    var aabb: AABB = _compute_aabb(_loaded_scene)

    if aabb.size == Vector3.ZERO:
        return

    # 调整相机位置以适配
    var max_dim: float = max(aabb.size.x, max(aabb.size.y, aabb.size.z))
    if max_dim < 0.001:
        max_dim = 1.0

    var distance: float = max_dim * 2.5
    var center: Vector3 = aabb.get_center()

    _camera.position = center + Vector3(distance, distance * 0.7, distance)
    _camera.look_at(center)

func _compute_aabb(node: Node) -> AABB:
    ## 递归计算节点的 AABB（返回值方式，因为 AABB 是值类型）
    var result: AABB = AABB()
    if node is MeshInstance3D:
        var mi: MeshInstance3D = node
        var mesh_aabb: AABB = mi.get_aabb()
        mesh_aabb = mi.global_transform * mesh_aabb
        result = mesh_aabb

    for child in node.get_children():
        var child_aabb: AABB = _compute_aabb(child)
        if child_aabb.size != Vector3.ZERO:
            if result.size == Vector3.ZERO:
                result = child_aabb
            else:
                result = result.merge(child_aabb)
    return result

func _on_rotate_toggled(button_pressed: bool) -> void:
    _is_rotating = button_pressed

func _on_fit_pressed() -> void:
    _fit_to_view()

func _on_zoom_in() -> void:
    _camera.position = _camera.position * 0.8

func _on_zoom_out() -> void:
    _camera.position = _camera.position * 1.2

func _process(_delta: float) -> void:
    if _is_rotating and _loaded_scene != null:
        _world_root.rotate_y(_delta * 0.5)
