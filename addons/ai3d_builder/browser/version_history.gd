@tool
class_name VersionHistory
extends VBoxContainer

## Phase 2B — 版本历史面板
## 显示当前版本、历史版本、SHA-256、扫描时间、版本状态

var _bridge: AssetRepositoryBridge
var _asset_id: String = ""
var _history_list: ItemList
var _current_version_label: Label

func _ready() -> void:
    _build_ui()

func _build_ui() -> void:
    var title := Label.new()
    title.text = "Version History"
    title.add_theme_font_size_override("font_size", 13)
    title.add_theme_color_override("font_color", Color(0.8, 0.8, 1.0))
    add_child(title)

    _current_version_label = Label.new()
    add_child(_current_version_label)

    _history_list = ItemList.new()
    _history_list.custom_minimum_size = Vector2(0, 80)
    _history_list.size_flags_vertical = Control.SIZE_EXPAND_FILL
    add_child(_history_list)

func show_history(asset_id: String, bridge: AssetRepositoryBridge) -> void:
    _asset_id = asset_id
    _bridge = bridge
    _refresh_history()

func _refresh_history() -> void:
    _history_list.clear()
    _current_version_label.text = ""

    if _bridge == null or _asset_id.is_empty():
        return

    var versions := _bridge.get_version_history(_asset_id)
    if versions.is_empty():
        _current_version_label.text = "No version history"
        return

    # 当前版本
    var current: Dictionary = versions.back()
    _current_version_label.text = "Current: v%d (%s)" % [
        versions.size(),
        current.get("asset_id", "").substr(0, 20) + "..."
    ]

    # 所有版本
    for i in range(versions.size()):
        var v: Dictionary = versions[i]
        var status: String = v.get("status", "active")
        var sha_short: String = v.get("sha256", "").substr(0, 12) + "..."
        var label_text := "v%d | %s | %s" % [i + 1, status, sha_short]
        _history_list.add_item(label_text)
        _history_list.set_item_metadata(i, v)
