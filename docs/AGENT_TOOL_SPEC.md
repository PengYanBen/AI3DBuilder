# AI 3D Environment Builder V1 --- Agent Tool Specification

**Purpose:** Contract for tools exposed to an LLM/agent through a local
MCP server or equivalent adapter.\
**Core rule:** The agent plans; deterministic services execute and
validate.

## 1. Common conventions

### 1.1 IDs

-   `asset_id`: stable ID from asset scanner.
-   `recipe_id`: stable ID for a building recipe.
-   `prefab_id`: stable ID for generated prefab.
-   `scan_id`, `operation_id`, `trace_id`: operation identifiers.

IDs are opaque strings. The agent must not construct IDs.

### 1.2 Common result envelope

All tools return:

``` json
{
  "ok": true,
  "data": {},
  "warnings": [],
  "errors": [],
  "trace_id": "trace_..."
}
```

On failure, `ok=false`, `errors` contains one or more objects:

``` json
{
  "code": "UNKNOWN_ASSET_ID",
  "message": "The requested asset ID does not exist.",
  "details": {}
}
```

Never return stack traces, secrets, or unrestricted absolute paths to
the agent.

### 1.3 Safety limits

Initial configurable limits: - Maximum assets per search response: 50. -
Maximum asset IDs per batch detail request: 100. - Maximum modules per
recipe: 300. - Maximum coordinate absolute value: 10,000 m. - Maximum
scale component: 100; minimum positive scale component: 0.001. - Maximum
thumbnail image dimension returned to a vision provider: configurable. -
Maximum request payload: configurable, initial 1 MiB excluding image
binary transport.

These are guardrails, not physical asset constraints. Reject
out-of-range input with a clear error.

### 1.4 Path policy

Normal tools accept IDs, not paths. `scan_asset_library` may accept a
configured `source_root_id`; it must not accept an arbitrary raw path
unless the local user explicitly enabled that capability. Canonicalize
paths and ensure they remain within allowlisted roots.

### 1.5 Coordinates

-   Units: meters.
-   World up: `+Y`.
-   Ground plane: `X-Z`.
-   Angles: degrees in JSON.
-   Generated building facade forward: `-Z` unless specified.
-   Position and rotation are in the recipe's declared coordinate frame.
-   Asset source coordinate frame and approved normalization transform
    remain separate.

## 2. Tool: `list_asset_libraries`

Purpose: list configured asset libraries.

Input:

``` json
{}
```

Output data:

``` json
{
  "libraries": [
    {
      "source_root_id": "lib_downtown",
      "display_name": "Downtown City MegaKit",
      "status": "configured"
    }
  ]
}
```

## 3. Tool: `scan_asset_library`

Purpose: scan or incrementally rescan a configured source library.

Input:

``` json
{
  "source_root_id": "lib_downtown",
  "mode": "incremental"
}
```

`mode`: `full` or `incremental`.

Output data:

``` json
{
  "scan_id": "scan_...",
  "discovered": 0,
  "analyzed": 0,
  "reused": 0,
  "failed": 0,
  "manifest_revision": "..."
}
```

The counts are runtime values, never prefilled assumptions.

## 4. Tool: `search_assets`

Purpose: find assets by semantic and measured properties.

Input:

``` json
{
  "query": "exterior wall segment",
  "category": "building_part",
  "subcategory": "wall",
  "tags_any": ["modular", "exterior"],
  "min_confidence": 0.6,
  "dimensions": {
    "min": [0.1, 0.1, 0.1],
    "max": [20.0, 20.0, 20.0]
  },
  "limit": 20,
  "include_needs_review": false
}
```

All fields optional except `limit` default. Unknown categories are
rejected or treated as no filter according to implementation docs;
prefer rejection for typos.

Output data:

``` json
{
  "assets": [
    {
      "asset_id": "asset_...",
      "display_name": "Wall segment",
      "category": "building_part",
      "subcategory": "wall",
      "dimensions_m": [4.0, 3.0, 0.25],
      "classification_confidence": 0.92,
      "review_status": "approved",
      "thumbnail_uri": "project-relative or tool-managed URI"
    }
  ],
  "next_cursor": null
}
```

Do not expose unrestricted local file paths. The adapter may expose a
tool-managed image content block for vision workflows.

## 5. Tool: `get_asset_details`

Purpose: return full analyzed metadata for one asset.

Input:

``` json
{
  "asset_id": "asset_..."
}
```

Output data includes: - source display name and safe project-relative
source reference - content hash - importer/analyzer versions - node/mesh
summary - local bounds and dimensions - source root transform - material
references - classification and evidence - connectors and provenance -
warnings/review status

Do not return huge vertex arrays or full mesh buffers.

## 6. Tool: `classify_assets`

Purpose: run hybrid classification on selected assets.

Input:

``` json
{
  "asset_ids": ["asset_1", "asset_2"],
  "mode": "hybrid",
  "allow_ai": true
}
```

`mode`: `rules`, `ai`, `hybrid`. `allow_ai=false` must force
deterministic-only operation.

Output data:

``` json
{
  "results": [
    {
      "asset_id": "asset_1",
      "category": "building_part",
      "subcategory": "wall",
      "confidence": 0.78,
      "evidence": ["filename_token:wall", "aspect_ratio_candidate"],
      "needs_review": true
    }
  ]
}
```

AI output is a proposal. It must not overwrite approved user
annotations.

## 7. Tool: `update_asset_annotation`

Purpose: save a human-approved semantic or connector annotation.

Input:

``` json
{
  "asset_id": "asset_...",
  "category": "building_part",
  "subcategory": "wall",
  "tags": ["modular", "exterior"],
  "facade_forward": [0, 0, -1],
  "review_status": "approved",
  "notes": "Verified in preview"
}
```

Only annotation fields may be changed. Extracted geometry facts cannot
be overwritten through this tool.

## 8. Tool: `suggest_connectors`

Purpose: generate candidate connectors from geometry/rules and
optionally AI suggestions.

Input:

``` json
{
  "asset_id": "asset_...",
  "mode": "hybrid",
  "allow_ai": true
}
```

Output:

``` json
{
  "asset_id": "asset_...",
  "connectors": [
    {
      "connector_id": "left_edge",
      "type": "wall_edge",
      "local_position": [-2.0, 1.5, 0.0],
      "local_rotation_deg": [0.0, -90.0, 0.0],
      "confidence": 0.7,
      "provenance": "rule_generated",
      "review_status": "needs_review"
    }
  ]
}
```

Candidate positions are based on the asset-local bounds and must
identify their reference frame. Do not mark inferred connectors approved
automatically unless the configured pack-specific rule explicitly
permits it.

## 9. Tool: `update_asset_connectors`

Purpose: approve, edit, or remove connector annotations.

Input:

``` json
{
  "asset_id": "asset_...",
  "connectors": [
    {
      "connector_id": "left_edge",
      "type": "wall_edge",
      "local_position": [-2.0, 1.5, 0.0],
      "local_rotation_deg": [0.0, -90.0, 0.0],
      "compatibility_tags": ["wall"],
      "review_status": "approved"
    }
  ]
}
```

Validate finite numbers, unique IDs, known connector types, and
configured bounds.

## 10. Tool: `create_building_recipe`

Purpose: create a draft recipe from a structured plan. It does not
generate geometry.

Input:

``` json
{
  "display_name": "Small Commercial Shop",
  "coordinate_frame": "godot_y_up_meters",
  "footprint_m": [8.0, 6.0],
  "floor_count": 1,
  "modules": [
    {
      "module_id": "front_wall",
      "asset_id": "asset_...",
      "placement": {
        "mode": "explicit",
        "position_m": [0.0, 0.0, -3.0],
        "rotation_deg": [0.0, 0.0, 0.0],
        "scale": [1.0, 1.0, 1.0]
      },
      "role": "wall"
    }
  ],
  "constraints": []
}
```

The actual recipe schema is `schemas/building_recipe_v1.json`. The tool
must validate against it and persist a draft with a `recipe_id`.

## 11. Tool: `validate_building_recipe`

Purpose: validate schema, asset references, connector constraints,
transforms, and configured geometry rules.

Input:

``` json
{
  "recipe_id": "recipe_..."
}
```

Output:

``` json
{
  "valid": false,
  "status": "needs_review",
  "issues": [
    {
      "severity": "warning",
      "code": "UNAPPROVED_CONNECTOR",
      "module_id": "front_wall",
      "message": "A required connector has not been approved."
    }
  ]
}
```

## 12. Tool: `compose_building`

Purpose: create a temporary composed preview scene from a validated or
explicitly draft recipe.

Input:

``` json
{
  "recipe_id": "recipe_...",
  "save_as_prefab": false,
  "allow_draft": true
}
```

Output:

``` json
{
  "composition_id": "composition_...",
  "status": "draft",
  "placed_modules": 1,
  "rejected_modules": 0,
  "preview_scene_ref": "generated preview reference",
  "report_ref": "report reference"
}
```

A draft composition must be clearly labeled and must not be presented as
approved.

## 13. Tool: `validate_building`

Purpose: run geometry and scene checks on a composition or prefab.

Input:

``` json
{
  "target_id": "composition_...",
  "target_type": "composition"
}
```

`target_type`: `composition` or `prefab`.

Output:

``` json
{
  "status": "passed",
  "checks": {
    "resource_load": "passed",
    "connector_alignment": "passed",
    "aabb_overlap": "warning",
    "collision_policy": "passed",
    "scene_structure": "passed"
  },
  "issues": []
}
```

AABB overlap is a broad-phase warning, not proof of mesh intersection.

## 14. Tool: `generate_godot_prefab`

Purpose: save an approved composition as a reusable `.tscn`.

Input:

``` json
{
  "composition_id": "composition_...",
  "prefab_name": "Shop_001",
  "require_validation_pass": true
}
```

Output:

``` json
{
  "prefab_id": "prefab_...",
  "scene_ref": "res://data/prefabs/buildings/Shop_001.tscn",
  "validation_report_ref": "report_..."
}
```

Do not allow arbitrary output paths. Sanitize prefab names and enforce
output root.

## 15. Tool: `render_preview`

Purpose: render a generated asset/composition/prefab in a deterministic
preview scene.

Input:

``` json
{
  "target_id": "prefab_...",
  "target_type": "prefab",
  "profile": "building_three_quarter",
  "show_connectors": true
}
```

Output:

``` json
{
  "status": "rendered",
  "image_ref": "tool-managed image reference",
  "report_ref": "report_..."
}
```

If rendering is unavailable, return `status: "unavailable"` with a
reason. Never fabricate a screenshot.

## 16. Tool: `get_operation_status`

Purpose: inspect a long-running scan/import/render task.

Input:

``` json
{
  "operation_id": "operation_..."
}
```

Output:

``` json
{
  "status": "running",
  "progress": 0.45,
  "message": "Analyzing imported scenes"
}
```

Statuses: `queued`, `running`, `succeeded`, `failed`, `cancelled`.

## 17. Agent operating procedure

For a request such as "build a two-storey shop":

1.  Call `list_asset_libraries`.
2.  Call `search_assets` for candidate walls, corners, doors, windows,
    floors, roofs.
3.  Call `get_asset_details` for shortlisted candidates.
4.  Inspect thumbnails and metadata; do not infer dimensions from
    thumbnails.
5.  Call `suggest_connectors` where connector metadata is missing.
6.  If required annotations are unapproved, ask for human review or
    produce a clearly marked draft.
7.  Call `create_building_recipe`.
8.  Call `validate_building_recipe`.
9.  Fix all errors; explain unresolved warnings.
10. Call `compose_building` with `save_as_prefab=false`.
11. Call `validate_building`.
12. Render preview and inspect it if available.
13. After approval and passing required checks, call
    `generate_godot_prefab`.
14. Return the prefab reference, validation summary, and remaining
    limitations.

The agent must never claim the building is complete merely because a
recipe was created.

## 18. Error codes

Minimum codes: - `UNKNOWN_LIBRARY` - `UNKNOWN_ASSET_ID` -
`UNKNOWN_RECIPE_ID` - `UNSUPPORTED_FORMAT` - `IMPORT_FAILED` -
`PATH_OUTSIDE_ALLOWED_ROOT` - `INVALID_SCHEMA` - `INVALID_TRANSFORM` -
`UNKNOWN_CONNECTOR_TYPE` - `CONNECTOR_MISMATCH` -
`CONNECTOR_OUT_OF_TOLERANCE` - `UNAPPROVED_CONNECTOR` -
`RESOURCE_LOAD_FAILED` - `COMPOSITION_FAILED` - `VALIDATION_FAILED` -
`RENDER_UNAVAILABLE` - `OUTPUT_PATH_REJECTED` - `OPERATION_NOT_FOUND` -
`INTERNAL_ERROR`

## 19. Contract versioning

Every tool response should include `api_version: "1.0"` either at
envelope level or in server metadata. Breaking changes require a new
major contract version. Manifest and recipe schema versions are
independent of the tool API version.
