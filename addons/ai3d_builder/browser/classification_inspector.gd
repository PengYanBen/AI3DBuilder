@tool
class_name ClassificationInspector
extends ScrollContainer

## Phase 3 Task 7 — Classification Inspector
## 只读显示资产的当前分类信息。
## 数据来源：通过 AssetRepositoryBridge.get_classification_detail_async() 从 Python Service 获取。

var _bridge: AssetRepositoryBridge
var _asset_id: String = ""
var _content_container: VBoxContainer
var _loading_label: Label
var _error_label: Label
var _state: String = "idle"  # idle / loading / success / error
var _request_generation: int = 0  # 请求代次，用于异步竞态保护

# 分类摘要区
var _category_label: Label
var _subcategory_label: Label
var _needs_review_badge: Label

# 分类详情区
var _role_label: Label
var _facade_orientation_label: Label
var _confidence_bar: ProgressBar
var _provenance_label: Label
var _classifier_label: Label

# Tags 区
var _tags_container: HBoxContainer

# Evidence 区
var _evidence_container: VBoxContainer

# Matched Rules 区
var _matched_rules_container: VBoxContainer

# Conflicts 区
var _conflicts_container: VBoxContainer

# 分类颜色映射
const CATEGORY_COLORS := {
    "architecture": Color(0.4, 0.6, 0.9),
    "structural": Color(0.5, 0.5, 0.7),
    "prop": Color(0.7, 0.5, 0.3),
    "nature": Color(0.3, 0.7, 0.4),
    "vehicle": Color(0.6, 0.4, 0.4),
    "character": Color(0.8, 0.4, 0.6),
    "environment": Color(0.3, 0.5, 0.6),
    "other": Color(0.5, 0.5, 0.5),
}

const PROVENANCE_COLORS := {
    "rules": Color(0.5, 0.7, 0.5),
    "ai": Color(0.7, 0.5, 0.9),
    "human": Color(0.9, 0.7, 0.3),
    "hybrid": Color(0.5, 0.5, 0.7),
    "unknown": Color(0.5, 0.5, 0.5),
}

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
    _loading_label.text = "Loading classification..."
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

    # === 分类摘要区 ===
    var summary_section := _create_section("Classification Summary")
    _content_container.add_child(summary_section)

    var summary_box := HBoxContainer.new()
    summary_box.add_theme_constant_override("separation", 8)
    summary_section.add_child(summary_box)

    _category_label = Label.new()
    _category_label.text = "—"
    _category_label.add_theme_font_size_override("font_size", 16)
    _category_label.add_theme_color_override("font_color", Color(0.8, 0.8, 1.0))
    summary_box.add_child(_category_label)

    _subcategory_label = Label.new()
    _subcategory_label.text = "—"
    _subcategory_label.add_theme_font_size_override("font_size", 14)
    _subcategory_label.add_theme_color_override("font_color", Color(0.7, 0.7, 0.9))
    summary_box.add_child(_subcategory_label)

    _needs_review_badge = Label.new()
    _needs_review_badge.text = " NEEDS REVIEW "
    _needs_review_badge.add_theme_font_size_override("font_size", 11)
    _needs_review_badge.add_theme_color_override("font_color", Color(0.9, 0.7, 0.2))
    _needs_review_badge.add_theme_color_override("font_outline_color", Color(0.4, 0.3, 0.1))
    _needs_review_badge.add_theme_constant_override("outline_size", 1)
    _needs_review_badge.visible = false
    summary_box.add_child(_needs_review_badge)

    # === 分类详情区 ===
    var detail_section := _create_section("Classification Details")
    _content_container.add_child(detail_section)

    var detail_grid := GridContainer.new()
    detail_grid.columns = 2
    detail_grid.add_theme_constant_override("h_separation", 12)
    detail_grid.add_theme_constant_override("v_separation", 4)
    detail_section.add_child(detail_grid)

    _role_label = _add_detail_row(detail_grid, "Role")
    _facade_orientation_label = _add_detail_row(detail_grid, "Facade Orientation")
    _provenance_label = _add_detail_row(detail_grid, "Provenance")
    _classifier_label = _add_detail_row(detail_grid, "Classifier")

    # Confidence 进度条
    var confidence_label := Label.new()
    confidence_label.text = "Confidence"
    confidence_label.add_theme_color_override("font_color", Color(0.6, 0.6, 0.6))
    detail_grid.add_child(confidence_label)

    _confidence_bar = ProgressBar.new()
    _confidence_bar.min_value = 0.0
    _confidence_bar.max_value = 1.0
    _confidence_bar.custom_minimum_size = Vector2(120, 16)
    _confidence_bar.show_percentage = false
    detail_grid.add_child(_confidence_bar)

    # === Tags 区 ===
    var tags_section := _create_section("Tags")
    _content_container.add_child(tags_section)

    _tags_container = HBoxContainer.new()
    _tags_container.add_theme_constant_override("separation", 4)
    tags_section.add_child(_tags_container)

    # === Evidence 区 ===
    var evidence_section := _create_section("Evidence")
    _content_container.add_child(evidence_section)

    _evidence_container = VBoxContainer.new()
    _evidence_container.add_theme_constant_override("separation", 2)
    evidence_section.add_child(_evidence_container)

    # === Matched Rules 区 ===
    var rules_section := _create_section("Matched Rules")
    _content_container.add_child(rules_section)

    _matched_rules_container = VBoxContainer.new()
    _matched_rules_container.add_theme_constant_override("separation", 2)
    rules_section.add_child(_matched_rules_container)

    # === Conflicts 区 ===
    var conflicts_section := _create_section("Conflicts")
    _content_container.add_child(conflicts_section)

    _conflicts_container = VBoxContainer.new()
    _conflicts_container.add_theme_constant_override("separation", 2)
    conflicts_section.add_child(_conflicts_container)

    # 初始状态：无数据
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

    var content_container := VBoxContainer.new()
    content_container.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    content_container.name = "Content"
    section.add_child(content_container)

    return section

func _add_detail_row(grid: GridContainer, label_text: String) -> Label:
    ## 在 GridContainer 中添加一行（标签 + 值），返回值 Label
    var label := Label.new()
    label.text = label_text
    label.add_theme_color_override("font_color", Color(0.6, 0.6, 0.6))
    grid.add_child(label)

    var value_label := Label.new()
    value_label.text = "—"
    value_label.add_theme_color_override("font_color", Color(0.9, 0.9, 0.9))
    grid.add_child(value_label)
    return value_label

func show_classification(asset_id: String) -> void:
    ## 显示指定资产的分类信息（异步从 Python Service 获取）
    _asset_id = asset_id
    _request_generation += 1  # 递增代次，使旧的异步回调失效
    _set_state("loading")

    if _bridge == null:
        _bridge = AssetRepositoryBridge.new()

    var current_generation := _request_generation
    _bridge.get_classification_detail_async(
        asset_id,
        _on_classification_loaded.bind(current_generation)
    )

func _on_classification_loaded(generation: int, response: Dictionary) -> void:
    ## 分类数据加载完成的回调（在主线程执行）
    # 异步竞态保护：验证响应是否属于当前请求代次
    if generation != _request_generation:
        # 旧请求的响应，丢弃
        return

    if response.get("status", "") != "ok":
        _set_state("error")
        var error_msg: String = response.get("error_message", "Unknown error")
        _error_label.text = "Error: " + error_msg
        return

    var data: Dictionary = response.get("data", {})
    var current: Dictionary = data.get("current", {})

    if current.is_empty():
        _set_state("idle")
        _clear_display()
        return

    _set_state("success")
    _display_classification(current)

func _display_classification(classification: Dictionary) -> void:
    ## 显示分类数据
    var category: String = classification.get("category", "other")
    var subcategory: String = classification.get("subcategory", "unknown")
    var role: String = classification.get("role", "none")
    var facade_orientation: String = classification.get("facade_orientation", "unknown")
    var confidence: float = classification.get("confidence", 0.0)
    var provenance: String = classification.get("provenance", "unknown")
    var needs_review: bool = classification.get("needs_review", true)
    var tags: Array = classification.get("tags", [])
    var evidence: Array = classification.get("evidence", [])
    var matched_rules: Array = classification.get("matched_rules", [])
    var conflicts: Array = classification.get("conflicts", [])
    var classifier_name: String = classification.get("classifier_name", "")
    var classifier_version: String = classification.get("classifier_version", "")

    # 分类摘要
    _category_label.text = category.capitalize()
    var cat_color: Color = CATEGORY_COLORS.get(category, Color(0.5, 0.5, 0.5))
    _category_label.add_theme_color_override("font_color", cat_color)

    _subcategory_label.text = subcategory.capitalize()

    _needs_review_badge.visible = needs_review

    # 分类详情
    _role_label.text = role if role != "none" else "—"
    _facade_orientation_label.text = facade_orientation.capitalize()

    _confidence_bar.value = confidence
    var confidence_color: Color
    if confidence >= 0.5:
        confidence_color = Color(0.3, 0.7, 0.3)
    elif confidence >= 0.3:
        confidence_color = Color(0.9, 0.7, 0.2)
    else:
        confidence_color = Color(0.9, 0.3, 0.3)
    _confidence_bar.modulate = confidence_color

    _provenance_label.text = provenance.capitalize()
    var prov_color: Color = PROVENANCE_COLORS.get(provenance, Color(0.5, 0.5, 0.5))
    _provenance_label.add_theme_color_override("font_color", prov_color)

    if classifier_name.is_empty():
        _classifier_label.text = "—"
    else:
        _classifier_label.text = classifier_name + " v" + classifier_version

    # Tags
    _display_tags(tags)

    # Evidence
    _display_evidence(evidence)

    # Matched Rules
    _display_matched_rules(matched_rules)

    # Conflicts
    _display_conflicts(conflicts)

func _display_tags(tags: Array) -> void:
    ## 显示标签列表
    for child in _tags_container.get_children():
        child.queue_free()

    if tags.is_empty():
        var no_tags := Label.new()
        no_tags.text = "No tags"
        no_tags.add_theme_color_override("font_color", Color(0.5, 0.5, 0.5))
        no_tags.add_theme_font_size_override("font_size", 11)
        _tags_container.add_child(no_tags)
        return

    for tag in tags:
        var tag_label := Label.new()
        tag_label.text = " " + str(tag) + " "
        tag_label.add_theme_font_size_override("font_size", 11)
        tag_label.add_theme_color_override("font_color", Color(0.6, 0.8, 0.6))
        tag_label.add_theme_color_override("font_outline_color", Color(0.2, 0.4, 0.2))
        tag_label.add_theme_constant_override("outline_size", 1)
        _tags_container.add_child(tag_label)

func _display_evidence(evidence: Array) -> void:
    ## 显示证据列表
    for child in _evidence_container.get_children():
        child.queue_free()

    if evidence.is_empty():
        var no_evidence := Label.new()
        no_evidence.text = "No evidence"
        no_evidence.add_theme_color_override("font_color", Color(0.5, 0.5, 0.5))
        no_evidence.add_theme_font_size_override("font_size", 11)
        _evidence_container.add_child(no_evidence)
        return

    for item in evidence:
        var item_label := Label.new()
        item_label.text = "• " + str(item)
        item_label.add_theme_font_size_override("font_size", 11)
        item_label.add_theme_color_override("font_color", Color(0.7, 0.7, 0.7))
        item_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
        _evidence_container.add_child(item_label)

func _display_matched_rules(matched_rules: Array) -> void:
    ## 显示匹配规则列表
    for child in _matched_rules_container.get_children():
        child.queue_free()

    if matched_rules.is_empty():
        var no_rules := Label.new()
        no_rules.text = "No matched rules"
        no_rules.add_theme_color_override("font_color", Color(0.5, 0.5, 0.5))
        no_rules.add_theme_font_size_override("font_size", 11)
        _matched_rules_container.add_child(no_rules)
        return

    for rule in matched_rules:
        if rule is Dictionary:
            var rule_label := Label.new()
            var rule_name: String = rule.get("rule_name", "unknown")
            var score: float = rule.get("score", 0.0)
            rule_label.text = "• " + rule_name + " (score: " + str(score) + ")"
            rule_label.add_theme_font_size_override("font_size", 11)
            rule_label.add_theme_color_override("font_color", Color(0.7, 0.7, 0.7))
            _matched_rules_container.add_child(rule_label)

func _display_conflicts(conflicts: Array) -> void:
    ## 显示冲突信息
    for child in _conflicts_container.get_children():
        child.queue_free()

    if conflicts.is_empty():
        var no_conflicts := Label.new()
        no_conflicts.text = "No conflicts"
        no_conflicts.add_theme_color_override("font_color", Color(0.5, 0.5, 0.5))
        no_conflicts.add_theme_font_size_override("font_size", 11)
        _conflicts_container.add_child(no_conflicts)
        return

    for conflict in conflicts:
        if conflict is Dictionary:
            var conflict_label := Label.new()
            var description: String = conflict.get("description", "Unknown conflict")
            conflict_label.text = "⚠ " + description
            conflict_label.add_theme_font_size_override("font_size", 11)
            conflict_label.add_theme_color_override("font_color", Color(0.9, 0.5, 0.3))
            conflict_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
            _conflicts_container.add_child(conflict_label)

func _clear_display() -> void:
    ## 清除所有显示内容
    _category_label.text = "—"
    _subcategory_label.text = "—"
    _needs_review_badge.visible = false
    _role_label.text = "—"
    _facade_orientation_label.text = "—"
    _confidence_bar.value = 0.0
    _provenance_label.text = "—"
    _classifier_label.text = "—"

    for child in _tags_container.get_children():
        child.queue_free()
    for child in _evidence_container.get_children():
        child.queue_free()
    for child in _matched_rules_container.get_children():
        child.queue_free()
    for child in _conflicts_container.get_children():
        child.queue_free()

func _set_state(new_state: String) -> void:
    ## 设置 UI 状态（idle / loading / success / error）
    _state = new_state

    _loading_label.visible = (new_state == "loading")
    _error_label.visible = (new_state == "error")

    # 在 loading 和 error 状态下隐藏内容区域
    var show_content := (new_state == "success" or new_state == "idle")
    for i in range(_content_container.get_child_count()):
        var child := _content_container.get_child(i)
        # 跳过 loading 和 error label
        if child == _loading_label or child == _error_label:
            continue
        child.visible = show_content
