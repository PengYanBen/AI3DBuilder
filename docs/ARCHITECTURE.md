# AI 3D Environment Builder V1 --- Architecture

**Document status:** V1 implementation specification\
**Target:** Codex-assisted implementation\
**Engine:** Godot 4.x\
**Primary language:** GDScript\
**Analysis/runtime support:** Godot Editor + headless CLI where
supported\
**Asset formats:** glTF/GLB first; FBX/OBJ only where the installed
Godot importer supports them reliably\
**Initial fixture:** Quaternius Downtown City MegaKit (user supplies the
downloaded files)

## 1. Product goal

Build a local-first tool that turns fragmented 3D asset libraries into
reusable, validated Godot scenes.

V1 must demonstrate this complete workflow:

1.  Scan a user-selected asset directory.
2.  Import supported source models into a Godot project.
3.  Extract deterministic geometry and scene metadata.
4.  Combine deterministic metadata with optional AI-assisted semantic
    classification.
5.  Store normalized asset records in a versioned manifest.
6.  Let an agent search assets and propose a building recipe.
7.  Validate and execute the recipe using deterministic placement rules.
8.  Save the result as a reusable `.tscn` prefab.
9.  Run structural validation and create a preview render.

The system must not depend on Blender, a cloud service, or a particular
LLM provider. AI classification is an optional provider integration; the
core scanner, composer, and validator must work without AI.

## 2. V1 non-goals

Do not implement these in V1:

-   Autonomous generation of an entire city from one prompt.
-   Runtime procedural destruction or physics simulation.
-   Automatic retopology, UV unwrapping, texture baking, or mesh repair.
-   Guaranteed semantic understanding of arbitrary meshes.
-   Web crawling or downloading third-party asset packs.
-   Automatic license/legal conclusions.
-   A general-purpose visual editor for all 3D workflows.
-   A dependency on Blender or Blender MCP.

## 3. Architectural principles

### 3.1 Deterministic core, probabilistic assistant

Geometry facts must come from the importer/engine, not an LLM: - Local
bounds and dimensions. - Node hierarchy and mesh count. - Transform
values. - Material and texture references. - Collision nodes, if
present. - Candidate connector positions derived from configured rules.

AI may suggest: - Semantic category and tags. - Likely use (wall, door,
window, roof, prop). - Candidate front/back/left/right orientation. -
Candidate connector type and confidence. - A building recipe using known
asset IDs.

Every AI suggestion is untrusted until validated. Low-confidence or
ambiguous suggestions must be marked `needs_review`.

### 3.2 Source assets are immutable

Never overwrite files in the imported source library. Generated
normalized metadata, thumbnails, recipes, and prefabs live in separate
output directories.

### 3.3 Stable identity

Every source asset gets a stable `asset_id` based on a normalized
relative path plus a content hash. A path rename or content change must
be detectable. Do not use a display name as a unique key.

### 3.4 Explicit coordinate contract

V1 canonical world convention: - Godot world up: `+Y`. - Horizontal
ground plane: `X-Z`. - Forward direction for generated building facades:
`-Z` unless a recipe explicitly overrides it. - Distances: meters. -
Angles in manifest JSON: degrees. - Godot transforms internally use
`Transform3D` / `Basis`; convert degrees at API boundaries. - Asset
source orientation and scale are recorded separately from normalized
placement transforms.

Do not silently rotate every imported asset to fit this convention.
Record the source transform and provide an explicit normalization
transform. A human may approve a normalization profile for an asset
pack.

### 3.5 Safe generation

The agent must never supply arbitrary GDScript or arbitrary filesystem
paths to builder tools. Tools accept schema-validated IDs and bounded
numeric transforms. Resolve paths only from the configured asset
registry. Reject paths outside configured roots.

## 4. High-level components

``` text
User / Agent
    |
    v
Agent Tool API (local MCP or equivalent adapter)
    |
    +--> Asset Library Service
    |       +--> Scanner
    |       +--> Import/Metadata Extractor
    |       +--> Thumbnail Renderer
    |       +--> Manifest Repository
    |
    +--> Classification Service
    |       +--> Rule-based features
    |       +--> Optional vision/LLM provider
    |       +--> Review queue
    |
    +--> Modular Composition Service
    |       +--> Connector resolver
    |       +--> Recipe validator
    |       +--> Placement solver
    |       +--> Scene assembler
    |
    +--> Godot Project Adapter
    |       +--> PackedScene instantiation
    |       +--> Resource/material handling
    |       +--> .tscn persistence
    |
    +--> Validation & Preview Service
            +--> Structural checks
            +--> Geometry checks
            +--> Headless/editor load test
            +--> Screenshot output
```

## 5. Recommended repository layout

``` text
AI3DEnvironmentBuilder/
├── project.godot
├── addons/
│   └── ai3d_builder/
│       ├── plugin.cfg
│       ├── plugin.gd
│       ├── core/
│       │   ├── asset_id.gd
│       │   ├── path_policy.gd
│       │   ├── manifest_repository.gd
│       │   └── result.gd
│       ├── scanner/
│       │   ├── asset_scanner.gd
│       │   ├── asset_analyzer.gd
│       │   └── thumbnail_service.gd
│       ├── classifier/
│       │   ├── classifier_interface.gd
│       │   ├── rules_classifier.gd
│       │   ├── ai_classifier_adapter.gd
│       │   └── review_queue.gd
│       ├── connectors/
│       │   ├── connector_generator.gd
│       │   └── connector_matcher.gd
│       ├── composer/
│       │   ├── recipe_validator.gd
│       │   ├── placement_solver.gd
│       │   └── building_composer.gd
│       ├── godot/
│       │   ├── prefab_generator.gd
│       │   └── scene_serializer.gd
│       ├── validator/
│       │   ├── asset_validator.gd
│       │   ├── recipe_validator.gd
│       │   ├── geometry_validator.gd
│       │   └── scene_validator.gd
│       └── tools/
│           └── agent_tool_router.gd
├── schemas/
│   ├── asset_manifest_v1.json
│   ├── building_recipe_v1.json
│   └── scene_manifest_v1.json
├── data/
│   ├── source/                 # user-supplied source packs; do not modify
│   ├── imported/               # Godot-imported resources
│   ├── manifests/
│   ├── thumbnails/
│   ├── recipes/
│   ├── prefabs/
│   ├── previews/
│   └── reports/
├── tests/
│   ├── fixtures/
│   ├── unit/
│   ├── integration/
│   └── acceptance/
└── docs/
    ├── ARCHITECTURE.md
    ├── DEVELOPMENT_PLAN.md
    └── AGENT_TOOL_SPEC.md
```

Codex may adjust filenames to fit idiomatic Godot conventions, but it
must preserve component boundaries and public tool contracts.

## 6. Asset ingestion pipeline

### 6.1 Supported inputs

V1 required: - `.glb` - `.gltf`

Best-effort, depending on Godot version/importer: - `.fbx` - `.obj`

For unsupported or failed imports, emit a structured error and continue
scanning other files. Do not mark a failed file as a valid asset.

### 6.2 Scan steps

1.  User configures one or more allowed source roots.
2.  Scanner enumerates supported files recursively.
3.  Reject symlinks or paths that resolve outside the allowed root.
4.  Compute SHA-256 and normalized relative path.
5.  Derive `asset_id`.
6.  Ask Godot's importer to import the source.
7.  Load the imported scene/resource.
8.  Traverse node hierarchy and collect mesh instances, transforms,
    materials, and collision nodes.
9.  Compute aggregate and per-mesh AABBs in a consistent asset-local
    coordinate space.
10. Generate a thumbnail using a controlled preview scene/camera.
11. Write/update manifest record and scan report.

The scanner must be incremental: unchanged content hash + importer
version + analyzer version can reuse prior results. If any of those
change, re-analyze.

### 6.3 Bounds and transforms

Store: - Original scene root transform. - Per-mesh local transform. -
Aggregate local AABB. - Aggregate dimensions. - A clearly named
reference frame for every AABB. - Optional normalized transform, only
after a normalization profile is approved.

Do not infer a meaningful pivot solely from the AABB center. Record the
imported root origin as `source_origin`; candidate pivots such as
`bottom_center` are suggestions, not facts.

### 6.4 Materials

Record material names, resource paths/UIDs where available,
shader/material type, and referenced textures where discoverable. Do not
duplicate or rewrite source materials during analysis.

## 7. Classification model

Classification is hybrid:

### Deterministic signals

-   Filename/path tokens.
-   Mesh and node names.
-   Dimensions and aspect ratios.
-   Mesh count.
-   Material names.
-   Presence of collision nodes.
-   Optional pack-specific metadata.

### AI signals

-   Rendered thumbnail(s).
-   Extracted metadata summary.
-   Candidate categories and tags.
-   Candidate facade direction and connector roles.

The classifier returns: - `category` - `subcategory` - `tags` -
`confidence` in `[0,1]` - `evidence` - `needs_review`

AI must not invent an asset ID or file path. It must select from IDs
supplied in the request.

Recommended category vocabulary: `building_part`, `building`, `road`,
`sidewalk`, `vehicle`, `vegetation`, `street_furniture`, `signage`,
`lighting`, `interior`, `terrain`, `other`.

Recommended subcategories include: `wall`, `wall_corner`, `door`,
`window`, `roof`, `floor`, `foundation`, `column`, `stairs`, `fence`,
`curb`, `road_segment`, `lamp`, `bench`, `traffic_light`, `tree`,
`unknown`.

Confidence policy: - `>= 0.85`: eligible for automatic use, subject to
geometric checks. - `0.60–0.849`: use only in draft recipes; flag for
review. - `< 0.60`: do not automatically use for structural assembly.

These are configurable thresholds, not claims about model accuracy.

## 8. Connector system

Connectors are typed attachment frames, not just points.

Each connector contains: - Local position. - Local orientation. -
Connector type. - Compatibility tags. - Optional dimensions/profile. -
Provenance (`manual`, `rule_generated`, `ai_suggested`). - Confidence
and review state.

Examples: - `wall_edge`: left/right wall edges. - `wall_top`: top edge
for upper-floor/roof attachment. - `door_opening`: opening boundary; not
a generic wall edge. - `window_opening`: window insertion boundary. -
`floor_edge`: floor tile edge. - `road_edge`: road/sidewalk connection.

A connector frame uses local `+Y` as up. Its `-Z` axis is the
outward/front direction unless overridden. The matcher transforms
connector frames into world space and tests: - Connector type
compatibility. - Position tolerance. - Orientation tolerance. - Optional
width/height compatibility. - Occupancy conflicts.

Default tolerances should be configurable (initial defaults: position
0.02 m, angle 2 degrees); validate against actual pack scale before
acceptance. These are engineering defaults, not guaranteed suitable for
every asset.

Do not auto-generate semantic door/window openings from arbitrary meshes
in V1. Use manual annotations, pack-specific rules, or AI suggestions
confirmed by a human.

## 9. Building composition

### 9.1 Recipe-first

Agent outputs a `building_recipe_v1` document. The composer never
accepts free-form prose as an execution plan.

Recipe entries reference known `asset_id` values and bounded transforms.
A recipe may include: - Building footprint. - Floor count and floor
height. - Modules and placement transforms. - Connector constraints. -
Material overrides by allowlisted material slot. - Collision policy. -
Validation requirements.

### 9.2 Composition algorithm

V1 uses a constrained, deterministic placement solver:

1.  Validate recipe schema and asset IDs.
2.  Load analyzed asset metadata.
3.  Apply approved normalization transforms.
4.  Resolve each module's local connector frames.
5.  Place the first/root module at the recipe origin.
6.  For each constrained attachment, align source connector frame to
    target connector frame.
7.  Check dimensions, orientation, occupied connector state, and
    collision candidates.
8.  Reject invalid placements; do not silently force-fit.
9.  Apply explicitly permitted scale only when recipe and asset metadata
    allow it.
10. Build a temporary preview scene.
11. Run validators.
12. Save only if validation policy passes, or save as `draft` with
    issues explicitly recorded.

### 9.3 Important limitation

A wall, door, and window are not necessarily interchangeable modules. A
window may be a complete wall section with a window mesh, or a
standalone window frame intended to sit inside an opening. The system
must model these as different assembly roles. Do not assume every
visible opening is a real geometric hole.

## 10. Godot scene generation

Use Godot-native resources and APIs: - `PackedScene` for reusable
scenes. - `ResourceLoader` for loading imported resources. - `Node3D`,
`MeshInstance3D`, `StaticBody3D`, `CollisionShape3D` as appropriate. -
`PackedScene.instantiate()` for instances. - `PackedScene.pack()` and
`ResourceSaver.save()` for persistence.

Generated prefab root convention:

``` text
Building_<stable_id> (Node3D)
├── Geometry (Node3D)
│   ├── Module_000 (Node3D or instantiated scene)
│   └── ...
├── Collision (Node3D)
├── Connectors (Node3D)          # optional debug/metadata nodes
└── Metadata (Node)              # optional script/resource reference
```

Do not duplicate imported meshes unless necessary. Prefer instancing
source scenes/resources to preserve reuse and reduce memory. Keep source
asset references stable within the project.

Generated `.tscn` must be saved under the configured generated output
root. Use relative `res://` resource paths. Never write to arbitrary
user paths from agent arguments.

## 11. Validation layers

### Asset validation

-   Resource loads successfully.
-   Mesh count is non-zero for mesh assets.
-   Bounds are finite and non-zero where expected.
-   Material references resolve.
-   No invalid transforms (NaN/Inf).
-   Source path remains inside allowed root.

### Connector validation

-   Connector transforms are finite.
-   Connector type is known.
-   Duplicate connector IDs are rejected.
-   Position/orientation tolerances are met.
-   No connector is consumed more than allowed.

### Recipe validation

-   Schema valid.
-   All asset IDs exist.
-   Numeric values within configured limits.
-   No unsupported material override.
-   No unresolved required connector.
-   No duplicate stable module IDs.

### Geometry validation

V1 may use conservative AABB checks for broad-phase overlap detection.
AABB overlap is not proof of mesh intersection. Report it as a candidate
overlap, and allow explicit exemptions for intended containment/overlap
(e.g. trim, decals, window frame). Do not claim exact mesh intersection
unless a real mesh-level test is implemented.

### Scene validation

-   Generated scene loads.
-   Expected node/instance count matches recipe.
-   Resource references resolve.
-   Collision policy is satisfied.
-   Preview image is produced when renderer is available.

## 12. Preview and visual feedback

Create a deterministic preview scene: - Neutral ground plane. - Fixed
orthographic/perspective camera chosen by preview profile. - Standard
lighting and neutral environment. - Optional connector debug markers. -
Optional asset IDs rendered as labels only in debug mode.

Save preview PNG and a machine-readable validation report. Visual AI
review is optional and must receive the actual generated screenshot, not
a textual guess.

For headless environments without a usable rendering backend, structural
validation must still pass/fail independently. Mark preview status as
`unavailable`, not as successful.

## 13. Agent integration boundary

Expose tools through a local adapter (MCP is acceptable) but keep tool
logic inside the Godot builder service. The transport layer must not
contain business logic.

Tool inputs must be JSON-schema validated. Use stable IDs, not arbitrary
filesystem paths. All tools return a consistent envelope:

``` json
{
  "ok": true,
  "data": {},
  "warnings": [],
  "errors": [],
  "trace_id": "..."
}
```

The adapter may be implemented in a separate lightweight process if the
chosen MCP SDK requires it. It communicates with the Godot project
through a documented local command/HTTP/stdio bridge. Do not assume
Godot has a built-in MCP server.

## 14. Configuration

Provide `project_settings` or a JSON config for: - Allowed source
roots. - Generated output root. - Supported extensions. - Unit scale and
coordinate profile. - Classification thresholds. - Connector
tolerances. - Maximum recipe modules. - Maximum dimensions/transform
values. - Preview settings. - AI provider configuration (secrets via
environment variables; never commit keys).

No API key is required for deterministic V1 operation.

## 15. Logging and reproducibility

Every scan, classification, composition, validation, and generation
operation must write: - Timestamp. - Tool/version. - Input IDs and
content hashes. - Configuration snapshot or config hash. - Result
status. - Warnings/errors. - Output paths relative to project root.

A composition must be reproducible from its recipe, manifest revision,
and configuration version.

## 16. Definition of Done

V1 is complete only when: 1. A test asset directory can be scanned
repeatedly without duplicate records. 2. At least one real asset pack is
analyzed and browsable. 3. Asset metadata includes bounds, dimensions,
source transform, materials, and stable IDs. 4. AI classification can be
disabled without breaking the workflow. 5. A human can correct
category/orientation/connector annotations. 6. A recipe referencing
known assets can be validated. 7. A building prefab can be generated and
saved as `.tscn`. 8. The generated scene reopens in Godot without
missing resources. 9. A validation report is generated. 10. Automated
tests cover scanner, manifest, connector matching, recipe validation,
and prefab generation.

## 17. Implementation cautions

-   Confirm the exact Godot 4 minor version before using APIs.
-   Prefer documented Godot APIs over editor-internal APIs.
-   Do not require Blender, Docker, CUDA, or a dedicated GPU.
-   Avoid loading every mesh into memory simultaneously; process assets
    incrementally.
-   Do not claim visual quality based only on a successful scene save.
-   Do not silently repair source assets or normalize their transforms.
-   Keep the first acceptance test small: one building assembled from a
    handful of known modules.
