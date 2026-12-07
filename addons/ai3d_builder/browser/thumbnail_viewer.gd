@tool
class_name ThumbnailViewer
extends VBoxContainer

## Phase 2B — 缩略图查看器
## 显示资产的四个视角缩略图：Front, Side, Top, Perspective

var _bridge: AssetRepositoryBridge
var _thumbnail_rects: Dictionary = {}  # view_name -> TextureRect
var _view_tabs: TabContainer
var _no_thumb_label: Label

func _ready() -> void:
    _build_ui()

func _build_ui() -> void:
    var title := Label.new()
    title.text = "Thumbnails"
    title.add_theme_font_size_override("font_size", 13)
    title.add_theme_color_override("font_color", Color(0.8, 0.8, 1.0))
    add_child(title)

    _view_tabs = TabContainer.new()
    _view_tabs.custom_minimum_size = Vector2(0, 160)
    add_child(_view_tabs)

    var views := ["perspective", "front", "side", "top"]
    for view in views:
        var tab := PanelContainer.new()
        tab.name = view.capitalize()
        _view_tabs.add_child(tab)

        var rect := TextureRect.new()
        rect.expand_mode = TextureRect.EXPAND_FIT_WIDTH_PROPORTIONAL
        rect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
        rect.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        rect.size_flags_vertical = Control.SIZE_EXPAND_FILL
        tab.add_child(rect)
        _thumbnail_rects[view] = rect

    _no_thumb_label = Label.new()
    _no_thumb_label.text = "No thumbnails available"
    _no_thumb_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
    _no_thumb_label.visible = false
    add_child(_no_thumb_label)

func show_thumbnails(asset_id: String) -> void:
    ## 显示指定资产的缩略图
    if _bridge == null:
        _bridge = AssetRepositoryBridge.new()

    var thumb_paths: Dictionary = _bridge.get_thumbnail_paths(asset_id)
    var has_any := false

    for view in ["perspective", "front", "side", "top"]:
        var rect: TextureRect = _thumbnail_rects[view]
        var path: String = thumb_paths.get(view, "")

        if not path.is_empty() and FileAccess.file_exists(path):
            var image := Image.load_from_file(path)
            if image != null:
                rect.texture = ImageTexture.create_from_image(image)
                has_any = true
            else:
                rect.texture = null
        else:
            rect.texture = null

    _no_thumb_label.visible = not has_any
    _view_tabs.visible = has_any
