class_name StatusPanel
extends Control

var _config_data: Dictionary = {}
var _config_status: String = "default"

var _vbox: VBoxContainer
var _godot_version_label: Label
var _project_path_label: Label
var _config_status_label: Label
var _source_roots_container: VBoxContainer
var _output_root_label: Label
var _plugin_version_label: Label

func _ready() -> void:
    _build_ui()

func _build_ui() -> void:
    _vbox = VBoxContainer.new()
    _vbox.name = "StatusPanelRoot"
    _vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    add_child(_vbox)

    var title := Label.new()
    title.text = "AI 3D Environment Builder - Status"
    title.add_theme_font_size_override("font_size", 16)
    _vbox.add_child(title)

    _vbox.add_child(HSeparator.new())

    _godot_version_label = Label.new()
    _godot_version_label.name = "GodotVersionLabel"
    _vbox.add_child(_godot_version_label)

    _project_path_label = Label.new()
    _project_path_label.name = "ProjectPathLabel"
    _vbox.add_child(_project_path_label)

    _config_status_label = Label.new()
    _config_status_label.name = "ConfigStatusLabel"
    _vbox.add_child(_config_status_label)

    var source_roots_title := Label.new()
    source_roots_title.text = "Source Roots:"
    source_roots_title.add_theme_font_size_override("font_size", 13)
    _vbox.add_child(source_roots_title)

    _source_roots_container = VBoxContainer.new()
    _source_roots_container.name = "SourceRootsContainer"
    _vbox.add_child(_source_roots_container)

    _output_root_label = Label.new()
    _output_root_label.name = "OutputRootLabel"
    _vbox.add_child(_output_root_label)

    _plugin_version_label = Label.new()
    _plugin_version_label.name = "PluginVersionLabel"
    _vbox.add_child(_plugin_version_label)

    update_display(_config_data, _config_status)

func update_display(config_data: Dictionary, config_status: String) -> void:
    _config_data = config_data
    _config_status = config_status

    if _godot_version_label == null:
        return

    _godot_version_label.text = "Godot Version: %s" % get_godot_version()
    _project_path_label.text = "Project Path: %s" % get_project_path()
    _config_status_label.text = "Config Status: %s" % config_status

    for child in _source_roots_container.get_children():
        child.queue_free()

    var source_roots: Array = config_data.get("source_roots", [])
    if source_roots.is_empty():
        var empty_label := Label.new()
        empty_label.text = "  (none configured)"
        _source_roots_container.add_child(empty_label)
    else:
        for root in source_roots:
            var root_label := Label.new()
            root_label.text = "  - %s" % str(root)
            _source_roots_container.add_child(root_label)

    var output_root: String = config_data.get("output_root", "res://data/")
    _output_root_label.text = "Output Root: %s" % output_root

    _plugin_version_label.text = "Plugin Version: %s" % get_plugin_version()

func get_godot_version() -> String:
    var version_info := Engine.get_version_info()
    return "%d.%d.%s" % [version_info["major"], version_info["minor"], version_info["patch"]]

func get_project_path() -> String:
    return ProjectSettings.globalize_path("res://")

func get_plugin_version() -> String:
    var config := ConfigFile.new()
    var err := config.load("res://addons/ai3d_builder/plugin.cfg")
    if err == OK:
        return config.get_value("plugin", "version", "unknown")
    return "unknown"
