extends SceneTree

func _init() -> void:
    var result := run_all_checks()
    if result["failed"] > 0:
        quit(1)
    else:
        quit(0)

func run_all_checks() -> Dictionary:
    var checks: Array[Dictionary] = []
    checks.append(check_project_godot())
    checks.append(check_plugin_files())
    checks.append(check_directory_structure())
    checks.append(check_schemas())
    checks.append(check_config_template())

    var total := checks.size()
    var passed := 0
    var failed := 0

    for check in checks:
        if check["passed"]:
            passed += 1
        else:
            failed += 1

    print("=== AI 3D Environment Builder - Smoke Test ===")
    for check in checks:
        var status := "PASS" if check["passed"] else "FAIL"
        print("[%s] %s: %s" % [status, check["name"], check["message"]])
    print("=== Results: %d/%d passed, %d failed ===" % [passed, total, failed])

    return {
        "total": total,
        "passed": passed,
        "failed": failed,
        "details": checks
    }

func check_project_godot() -> Dictionary:
    var path := "res://project.godot"
    if not FileAccess.file_exists(path):
        return {"name": "project.godot", "passed": false, "message": "File not found"}

    var file := FileAccess.open(path, FileAccess.READ)
    if file == null:
        return {"name": "project.godot", "passed": false, "message": "Cannot open file"}

    var content := file.get_as_text()
    file.close()

    if not content.contains("config_version=5"):
        return {"name": "project.godot", "passed": false, "message": "config_version is not 5"}

    if not content.contains("AI 3D Environment Builder"):
        return {"name": "project.godot", "passed": false, "message": "Project name not found"}

    return {"name": "project.godot", "passed": true, "message": "Valid project configuration"}

func check_plugin_files() -> Dictionary:
    var cfg_path := "res://addons/ai3d_builder/plugin.cfg"
    var gd_path := "res://addons/ai3d_builder/plugin.gd"

    if not FileAccess.file_exists(cfg_path):
        return {"name": "plugin_files", "passed": false, "message": "plugin.cfg not found"}

    if not FileAccess.file_exists(gd_path):
        return {"name": "plugin_files", "passed": false, "message": "plugin.gd not found"}

    var cfg_file := FileAccess.open(cfg_path, FileAccess.READ)
    if cfg_file == null:
        return {"name": "plugin_files", "passed": false, "message": "Cannot read plugin.cfg"}
    var cfg_content := cfg_file.get_as_text()
    cfg_file.close()

    if not cfg_content.contains("[plugin]"):
        return {"name": "plugin_files", "passed": false, "message": "plugin.cfg missing [plugin] section"}

    if not cfg_content.contains("script=\"plugin.gd\""):
        return {"name": "plugin_files", "passed": false, "message": "plugin.cfg missing script reference"}

    return {"name": "plugin_files", "passed": true, "message": "Plugin files present and valid"}

func check_directory_structure() -> Dictionary:
    var required_dirs := [
        "res://addons/ai3d_builder/core/",
        "res://addons/ai3d_builder/scanner/",
        "res://addons/ai3d_builder/classifier/",
        "res://addons/ai3d_builder/connectors/",
        "res://addons/ai3d_builder/composer/",
        "res://addons/ai3d_builder/godot/",
        "res://addons/ai3d_builder/validator/",
        "res://addons/ai3d_builder/tools/",
        "res://data/source/",
        "res://data/imported/",
        "res://data/manifests/",
        "res://data/thumbnails/",
        "res://data/recipes/",
        "res://data/prefabs/",
        "res://data/previews/",
        "res://data/reports/",
        "res://tests/fixtures/",
        "res://tests/unit/",
        "res://tests/integration/",
        "res://tests/acceptance/"
    ]

    var missing: Array[String] = []
    for dir_path in required_dirs:
        var dir := DirAccess.open(dir_path)
        if dir == null:
            missing.append(dir_path)

    if not missing.is_empty():
        return {"name": "directory_structure", "passed": false, "message": "Missing directories: %s" % ", ".join(missing)}

    return {"name": "directory_structure", "passed": true, "message": "All %d required directories present" % required_dirs.size()}

func check_schemas() -> Dictionary:
    var schema_files := [
        "res://schemas/asset_manifest_v1.json",
        "res://schemas/building_recipe_v1.json",
        "res://schemas/scene_manifest_v1.json"
    ]

    var missing: Array[String] = []
    for schema_path in schema_files:
        if not FileAccess.file_exists(schema_path):
            missing.append(schema_path)

    if not missing.is_empty():
        return {"name": "schemas", "passed": false, "message": "Missing schema files: %s" % ", ".join(missing)}

    return {"name": "schemas", "passed": true, "message": "All %d schema files present" % schema_files.size()}

func check_config_template() -> Dictionary:
    var path := "res://data/config_template.json"
    if not FileAccess.file_exists(path):
        return {"name": "config_template", "passed": false, "message": "config_template.json not found"}

    var file := FileAccess.open(path, FileAccess.READ)
    if file == null:
        return {"name": "config_template", "passed": false, "message": "Cannot read config_template.json"}

    var json_text := file.get_as_text()
    file.close()

    var json := JSON.new()
    var err := json.parse(json_text)
    if err != OK:
        return {"name": "config_template", "passed": false, "message": "Invalid JSON: %s" % json.get_error_message()}

    var data := json.data as Dictionary
    if data == null:
        return {"name": "config_template", "passed": false, "message": "JSON root is not a Dictionary"}

    var required_fields := [
        "source_roots", "output_root", "supported_extensions",
        "unit_scale", "coordinate_profile", "classification_thresholds",
        "connector_tolerances", "max_recipe_modules",
        "preview_settings", "ai_provider"
    ]
    var missing_fields: Array[String] = []
    for field in required_fields:
        if not data.has(field):
            missing_fields.append(field)

    if not missing_fields.is_empty():
        return {"name": "config_template", "passed": false, "message": "Missing fields: %s" % ", ".join(missing_fields)}

    return {"name": "config_template", "passed": true, "message": "Valid config template with all required fields"}
