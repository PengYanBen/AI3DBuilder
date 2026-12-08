# AI 3D Environment Builder V1

A local-first tool that turns fragmented 3D asset libraries into reusable, validated Godot scenes.

## Prerequisites

- **Godot 4.7.2-stable** (or compatible 4.x version)
- No Blender, Docker, or GPU required

## How to Open the Project

### Windows
```
"D:\godotLearn\Godot_v4.7.2-stable_win64.exe" --editor "D:\godotLearn\AI3DEnvironmentBuilder"
```

### Linux
```
./godot --editor /path/to/AI3DEnvironmentBuilder
```

### macOS
```
Godot.app/Contents/MacOS/Godot --editor /path/to/AI3DEnvironmentBuilder
```

## How to Run the Smoke Test

### Windows
```
"D:\godotLearn\Godot_v4.7.2-stable_win64_console.exe" --headless --script res://tests/smoke_test.gd --path "D:\godotLearn\AI3DEnvironmentBuilder"
```

### Linux
```
./godot --headless --script res://tests/smoke_test.gd --path /path/to/AI3DEnvironmentBuilder
```

### macOS
```
Godot.app/Contents/MacOS/Godot --headless --script res://tests/smoke_test.gd --path /path/to/AI3DEnvironmentBuilder
```

## How to Enable/Disable the Plugin

1. Open the project in Godot Editor
2. Go to **Project → Project Settings → Plugins**
3. Toggle "AI 3D Builder" on/off
4. When enabled, a status panel appears in the bottom panel showing:
   - Godot version
   - Project path
   - Configuration status (loaded/default)
   - Configured source roots
   - Output root
   - Plugin version

## Directory Structure

See `docs/ARCHITECTURE.md` section 5 for the full repository layout.

Key directories:
- `addons/ai3d_builder/` — Editor plugin with core, scanner, classifier, connectors, composer, godot, validator, tools subdirectories
- `data/` — Runtime data: source assets, imported resources, manifests, thumbnails, recipes, prefabs, previews, reports
- `schemas/` — JSON Schema definitions for asset manifest, building recipe, and scene manifest
- `tests/` — Unit, integration, and acceptance tests with fixtures
- `docs/` — Architecture, development plan, and agent tool specification

## Configuration

Copy `data/config_template.json` to `data/config.json` and modify as needed. The template includes:

| Field | Default | Description |
|-------|---------|-------------|
| `source_roots` | `[]` | List of allowed source asset directories |
| `output_root` | `res://data/` | Root for generated outputs |
| `supported_extensions` | `[".glb", ".gltf"]` | Supported model file extensions |
| `unit_scale` | `1.0` | Scale factor for unit conversion |
| `coordinate_profile` | `godot_y_up_meters` | Coordinate system convention |
| `classification_thresholds` | `{auto_approve: 0.85, draft_eligible: 0.60}` | AI classification confidence thresholds |
| `connector_tolerances` | `{position_m: 0.02, angle_deg: 2.0}` | Connector matching tolerances |
| `max_recipe_modules` | `300` | Maximum modules per building recipe |
| `preview_settings` | `{camera_profile: "building_three_quarter", resolution: [1024, 768]}` | Preview rendering settings |
| `ai_provider` | `{enabled: false, ...}` | AI provider configuration (disabled by default) |

**Note:** API keys are never stored in config files. The `api_key_env` field only records the environment variable name (e.g., `NVIDIA_API_KEY`). Actual keys are read from the `.env` file or system environment.

## Current Phase

**Phase 3: Hybrid Classification and Human Correction** — In Progress

Phase 0 (Repository Bootstrap) and Phase 1 (Scanner and Deterministic Analyzer) are complete.
Phase 2A (Manifest Repository) and Phase 2B (Asset Browser GUI) are complete.
Phase 3 Task 7 (Classification UI Service) Step 3-4.2.2 (Cross-module consistency) is complete with 68 tests passing.

See `docs/DEVELOPMENT_PLAN.md` for the full roadmap and `docs/DEVELOPMENT_POLICY.md` for quality management standards.
