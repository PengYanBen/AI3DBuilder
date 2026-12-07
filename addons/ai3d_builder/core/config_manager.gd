class_name ConfigManager
extends RefCounted

var _config: Dictionary = {}
var _config_status: String = "default"

func _init() -> void:
    _config = get_default_config()

func load_config(config_path: String = "res://data/config.json") -> Dictionary:
    if not FileAccess.file_exists(config_path):
        _config_status = "default"
        _config = get_default_config()
        return _config

    var file := FileAccess.open(config_path, FileAccess.READ)
    if file == null:
        push_warning("ConfigManager: Failed to open config file at %s, using defaults" % config_path)
        _config_status = "default"
        _config = get_default_config()
        return _config

    var json_text := file.get_as_text()
    file.close()

    var json := JSON.new()
    var err := json.parse(json_text)
    if err != OK:
        push_warning("ConfigManager: Failed to parse config JSON at %s: %s, using defaults" % [config_path, json.get_error_message()])
        _config_status = "default"
        _config = get_default_config()
        return _config

    var parsed := json.data as Dictionary
    if parsed == null:
        push_warning("ConfigManager: Config JSON root is not a Dictionary, using defaults")
        _config_status = "default"
        _config = get_default_config()
        return _config

    _config = _merge_with_defaults(parsed)
    _config_status = "loaded"
    return _config

func get_config() -> Dictionary:
    return _config

func get_config_status() -> String:
    return _config_status

func get_default_config() -> Dictionary:
    return {
        "source_roots": [],
        "output_root": "res://data/",
        "supported_extensions": [".glb", ".gltf"],
        "unit_scale": 1.0,
        "coordinate_profile": "godot_y_up_meters",
        "classification_thresholds": {
            "auto_approve": 0.85,
            "draft_eligible": 0.60
        },
        "connector_tolerances": {
            "position_m": 0.02,
            "angle_deg": 2.0
        },
        "max_recipe_modules": 300,
        "preview_settings": {
            "camera_profile": "building_three_quarter",
            "resolution": [1024, 768]
        },
        "ai_provider": {
            "enabled": false,
            "provider": null,
            "api_key_env": "NVIDIA_API_KEY"
        }
    }

func _merge_with_defaults(parsed: Dictionary) -> Dictionary:
    var defaults := get_default_config()
    var result := defaults.duplicate(true)
    for key in parsed:
        if result.has(key):
            if typeof(result[key]) == TYPE_DICTIONARY and typeof(parsed[key]) == TYPE_DICTIONARY:
                result[key] = _merge_dicts(result[key], parsed[key])
            else:
                result[key] = parsed[key]
        else:
            result[key] = parsed[key]
    return result

func _merge_dicts(base: Dictionary, override: Dictionary) -> Dictionary:
    var result := base.duplicate(true)
    for key in override:
        if result.has(key) and typeof(result[key]) == TYPE_DICTIONARY and typeof(override[key]) == TYPE_DICTIONARY:
            result[key] = _merge_dicts(result[key], override[key])
        else:
            result[key] = override[key]
    return result
