@tool
class_name AnnotationEditor
extends VBoxContainer

## Phase 2B — 标注编辑器
## Phase 3 Task 7 — 移除分类修改控件，分类修改统一通过 ClassificationEditor 进行
## 只保留标签和使用说明编辑功能

signal annotation_changed(asset_id: String)

var _bridge: AssetRepositoryBridge
var _asset_id: String = ""

var _tag_edit: LineEdit
var _notes_edit: TextEdit
var _save_btn: Button
var _review_status_label: Label

func _ready() -> void:
	_build_ui()

func _build_ui() -> void:
	var title := Label.new()
	title.text = "Annotations"
	title.add_theme_font_size_override("font_size", 13)
	title.add_theme_color_override("font_color", Color(0.8, 0.8, 1.0))
	add_child(title)

	# 审查状态（只读显示）
	_review_status_label = Label.new()
	add_child(_review_status_label)

	# 标签
	var tag_label := Label.new()
	tag_label.text = "Tags (comma-separated):"
	add_child(tag_label)

	_tag_edit = LineEdit.new()
	_tag_edit.placeholder_text = "e.g. wooden, chair, indoor"
	add_child(_tag_edit)

	# 使用说明
	var notes_label := Label.new()
	notes_label.text = "Usage Notes:"
	add_child(notes_label)

	_notes_edit = TextEdit.new()
	_notes_edit.custom_minimum_size = Vector2(0, 60)
	_notes_edit.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	add_child(_notes_edit)

	# 保存按钮
	_save_btn = Button.new()
	_save_btn.text = "Save Annotations"
	_save_btn.pressed.connect(_on_save_pressed)
	add_child(_save_btn)

func set_asset(asset_id: String, bridge: AssetRepositoryBridge) -> void:
	_asset_id = asset_id
	_bridge = bridge
	_load_existing_annotations()

func _load_existing_annotations() -> void:
	if _bridge == null or _asset_id.is_empty():
		return

	var detail := _bridge.get_asset_detail(_asset_id)
	if detail.is_empty():
		return

	var review: Dictionary = detail.get("review", {})
	_review_status_label.text = "Review Status: " + review.get("status", "unreviewed")

	var annotations: Dictionary = detail.get("annotations", {})
	var tags_entry: Variant = annotations.get("tags", {})
	if tags_entry is Dictionary:
		_tag_edit.text = tags_entry.get("value", "")
	else:
		_tag_edit.text = ""

	var notes_entry: Variant = annotations.get("usage_notes", {})
	if notes_entry is Dictionary:
		_notes_edit.text = notes_entry.get("value", "")
	else:
		_notes_edit.text = ""

func _on_save_pressed() -> void:
	if _bridge == null or _asset_id.is_empty():
		return

	# 保存标签
	if not _tag_edit.text.is_empty():
		_bridge.set_annotation(_asset_id, "tags", _tag_edit.text, "editor")

	# 保存使用说明
	if not _notes_edit.text.is_empty():
		_bridge.set_annotation(_asset_id, "usage_notes", _notes_edit.text, "editor")

	annotation_changed.emit(_asset_id)

	# 刷新审查状态显示
	var detail := _bridge.get_asset_detail(_asset_id)
	var review: Dictionary = detail.get("review", {})
	_review_status_label.text = "Review Status: " + review.get("status", "unreviewed")
