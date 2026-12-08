@tool
class_name AI3DBuilderPlugin
extends EditorPlugin

var _config_manager: ConfigManager
var _status_panel: StatusPanel
var _asset_browser: AssetBrowser
var _recipe_composer_panel: RecipeComposerPanel

func _enter_tree() -> void:
    _config_manager = ConfigManager.new()
    _config_manager.load_config()

    _status_panel = StatusPanel.new()
    _status_panel.update_display(_config_manager.get_config(), _config_manager.get_config_status())

    add_control_to_bottom_panel(_status_panel, "AI 3D Builder")

    # Phase 2B: Asset Browser
    _asset_browser = AssetBrowser.new()
    add_control_to_bottom_panel(_asset_browser, "Asset Browser")

    # Phase 5: Recipe Composer
    _recipe_composer_panel = RecipeComposerPanel.new()
    add_control_to_bottom_panel(_recipe_composer_panel, "Recipe Composer")

func _exit_tree() -> void:
    if _recipe_composer_panel != null:
        remove_control_from_bottom_panel(_recipe_composer_panel)
        _recipe_composer_panel.queue_free()
        _recipe_composer_panel = null

    if _asset_browser != null:
        remove_control_from_bottom_panel(_asset_browser)
        _asset_browser.queue_free()
        _asset_browser = null

    if _status_panel != null:
        remove_control_from_bottom_panel(_status_panel)
        _status_panel.queue_free()
        _status_panel = null

    _config_manager = null
