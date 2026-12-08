@tool
class_name RecipeComposerBridge
extends RefCounted

## Phase 5 — Recipe Composer Bridge
## GDScript 数据访问层，通过 Python 子进程执行 Recipe 组合。
## 与 AssetRepositoryBridge 的模式一致：JSON 文件接口 + OS.execute()。

const SERVICE_SCRIPT := "tools/python/recipe/recipe_composer_service.py"
const REQUEST_TIMEOUT_MS := 30000

var _python_path: String = ""
var _project_root: String = ""
var _request_dir: String = ""

func _init() -> void:
    _project_root = ProjectSettings.globalize_path("res://")
    _request_dir = _project_root + "data/tmp/recipe_requests"
    _ensure_request_dir()
    _python_path = _detect_python_path()

func _detect_python_path() -> String:
    var env_path: String = OS.get_environment("AI3D_PYTHON_PATH")
    if not env_path.is_empty() and FileAccess.file_exists(env_path):
        return env_path
    var settings_path: String = ProjectSettings.get_setting(
        "ai3d_builder/python_path", ""
    )
    if not settings_path.is_empty() and FileAccess.file_exists(settings_path):
        return settings_path
    var common_paths: Array[String] = [
        "C:/Users/11581/.local/bin/python3.14.exe",
        "python",
        "python3",
    ]
    for p in common_paths:
        if FileAccess.file_exists(p):
            return p
    return "python"

func _ensure_request_dir() -> void:
    if not DirAccess.dir_exists_absolute(_request_dir):
        DirAccess.make_dir_recursive_absolute(_request_dir)

func _generate_request_id() -> String:
    var unix_time := Time.get_unix_time_from_system()
    var usec := int((unix_time - floor(unix_time)) * 1000000)
    var pid := OS.get_process_id()
    var random := randi() % 1000000
    return "req_%d_%d_%06d" % [int(unix_time) * 1000000 + usec, pid, random]

func _write_request_file(request: Dictionary) -> String:
    var request_id: String = request.get("request_id", _generate_request_id())
    var file_path := _request_dir + "/" + request_id + ".json"
    while FileAccess.file_exists(file_path):
        request_id = _generate_request_id()
        request["request_id"] = request_id
        file_path = _request_dir + "/" + request_id + ".json"

    var tmp_path := file_path + ".tmp"
    var file := FileAccess.open(tmp_path, FileAccess.WRITE)
    if file == null:
        return ""
    file.store_string(JSON.stringify(request))
    file.close()

    var err := DirAccess.rename_absolute(tmp_path, file_path)
    if err != OK:
        DirAccess.remove_absolute(tmp_path)
        return ""
    return file_path

func _execute_python_service(request_path: String) -> Dictionary:
    var service_script := _project_root + SERVICE_SCRIPT
    var args := [service_script, "--request-file", request_path,
                 "--project-root", _project_root]
    var output := []
    var exit_code := OS.execute(_python_path, args, output, false)

    if exit_code == 0:
        _cleanup_request_file(request_path)

    if exit_code != 0:
        return {
            "status": "error",
            "error_code": "INTERNAL_ERROR",
            "error_message": "Python service exited with code %d" % exit_code
        }

    if output.is_empty():
        return {
            "status": "error",
            "error_code": "INTERNAL_ERROR",
            "error_message": "No output from Python service"
        }

    var response_text: String = output[0]
    var json := JSON.new()
    var err := json.parse(response_text)
    if err != OK:
        return {
            "status": "error",
            "error_code": "PARSE_ERROR",
            "error_message": "Failed to parse Python service response"
        }

    var response := json.data as Dictionary
    if response == null:
        return {
            "status": "error",
            "error_code": "PARSE_ERROR",
            "error_message": "Python service response is not a Dictionary"
        }
    return response

func _cleanup_request_file(request_path: String) -> void:
    if FileAccess.file_exists(request_path):
        DirAccess.remove_absolute(request_path)

# ============================================================================
# Public API
# ============================================================================

func list_recipes_async(callback: Callable) -> void:
    ## 异步列出所有可用 Recipe
    ## callback 签名: callback(response: Dictionary) -> void
    var request_id := _generate_request_id()
    var request := {
        "request_id": request_id,
        "action": "list_recipes",
        "params": {}
    }
    var request_path := _write_request_file(request)
    if request_path.is_empty():
        callback.call({
            "status": "error",
            "error_code": "IO_ERROR",
            "error_message": "Failed to write request file"
        })
        return

    WorkerThreadPool.add_task(
        _python_service_task.bind(request_path, callback),
        false,
        "recipe_list_" + request_id
    )

func compose_async(recipe_id: String, callback: Callable) -> void:
    ## 异步执行 Recipe 组合
    ## callback 签名: callback(response: Dictionary) -> void
    var request_id := _generate_request_id()
    var request := {
        "request_id": request_id,
        "action": "compose",
        "params": {"recipe_id": recipe_id}
    }
    var request_path := _write_request_file(request)
    if request_path.is_empty():
        callback.call({
            "status": "error",
            "error_code": "IO_ERROR",
            "error_message": "Failed to write request file"
        })
        return

    WorkerThreadPool.add_task(
        _python_service_task.bind(request_path, callback),
        false,
        "recipe_compose_" + request_id
    )

func _python_service_task(
    request_path: String,
    callback: Callable
) -> void:
    var response := _execute_python_service(request_path)
    callback.call_deferred(response)
