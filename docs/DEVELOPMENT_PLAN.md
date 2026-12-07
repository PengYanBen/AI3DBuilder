# AI 3D Environment Builder V1 --- Development Plan

**Execution style:** Codex implements one phase at a time.\
**Rule:** Do not start the next phase until the current phase's
acceptance criteria and tests pass.

## 1. Global implementation rules for Codex

1.  Read `ARCHITECTURE.md`, `AGENT_TOOL_SPEC.md`, and all schemas before
    coding.
2.  Confirm the installed Godot 4.x version and record it in
    `project.godot`/README.
3.  Do not add Blender, Docker, or GPU-only dependencies.
4.  Do not invent asset dimensions or connector data. Extract or mark
    unknown.
5.  Keep AI provider integration optional behind an interface.
6.  Never overwrite source asset files.
7.  Every phase must include tests, logs, and a short implementation
    report.
8.  Do not claim a feature works unless a test or reproducible manual
    verification proves it.
9.  If an API is uncertain, inspect the installed Godot API/docs or run
    a minimal test before building on it.
10. Keep the project runnable after every phase.

## 2. Phase 0 --- Repository bootstrap

### Tasks

-   Create a Godot 4 project.
-   Create the directory structure from `ARCHITECTURE.md`.
-   Add project configuration and a minimal editor plugin or main tool
    scene.
-   Add version/config reporting.
-   Add a README with exact run/import/test commands.
-   Add a sample fixture directory containing only small test assets or
    placeholders.

### Acceptance criteria

-   Project opens in the selected Godot version.
-   No missing scripts/resources.
-   A status screen reports Godot version, project paths, and configured
    roots.
-   Tests can be invoked using documented commands.

### Deliverables

-   `project.godot`
-   `README.md`
-   initial plugin/tool shell
-   config template
-   smoke test

## 3. Phase 1 --- Scanner and deterministic analyzer

### Tasks

-   Implement allowed-root path policy.
-   Recursively scan supported model extensions.
-   Normalize relative paths and compute SHA-256.
-   Create stable asset IDs.
-   Trigger/verify Godot import.
-   Load imported scenes/resources.
-   Traverse nodes and collect:
    -   node paths/types
    -   mesh instance count
    -   per-mesh local transforms
    -   aggregate and per-mesh AABBs
    -   dimensions
    -   material names/resource paths
    -   collision node presence
    -   source root transform
-   Generate a scan report.
-   Support incremental rescans.

### Required tests

-   Nested directories are scanned.
-   Unsupported extensions are skipped with a reason.
-   Duplicate content handling is deterministic.
-   A changed file is re-analyzed.
-   A file outside allowed roots is rejected.
-   Invalid or unimportable models do not crash the full scan.
-   Zero-size or non-finite bounds are reported, not silently corrected.

### Acceptance criteria

-   Scan a small fixture pack and produce valid records.
-   Run the same scan twice; unchanged assets are reused.
-   Every record identifies its coordinate/bounds reference frame.

## 4. Phase 2 --- Manifest repository and asset browser

### Tasks

-   Implement `asset_manifest_v1.json` schema validation.
-   Store one manifest per library or one consolidated manifest with
    stable IDs.
-   Add repository operations: create, read, update annotations, query.
-   Add thumbnail path and scan state.
-   Add a minimal Godot browser:
    -   category filter
    -   search by ID/name/tag
    -   selected asset details
    -   thumbnail or 3D preview
    -   warnings and review state

### Required tests

-   Manifest round-trip serialization.
-   Missing optional fields handled correctly.
-   Unknown schema version rejected with clear error.
-   Asset IDs unique.
-   Annotation updates do not overwrite extracted geometry facts.

### Acceptance criteria

-   User can browse scanned assets and inspect dimensions, transforms,
    materials, and status.
-   Metadata can be exported to JSON and reloaded.

## 5. Phase 3 --- Hybrid classification and human correction

### Tasks

-   Implement deterministic classifier using filename, node names,
    dimensions, and material names.
-   Define provider-neutral AI classifier interface.
-   AI input includes only selected thumbnails and metadata.
-   AI output must conform to a strict schema and reference supplied
    asset IDs.
-   Add confidence thresholds and `needs_review`.
-   Add manual override fields that preserve original classifier output
    and provenance.
-   Add a review UI for category, subcategory, tags, facade direction,
    and candidate role.

### Required tests

-   Classifier works with AI disabled.
-   Invalid AI JSON is rejected.
-   AI cannot introduce unknown asset IDs.
-   Manual override survives rescans unless user explicitly resets it.
-   Low-confidence classification is not auto-approved.

### Acceptance criteria

-   A scanned library can be categorized with or without an AI provider.
-   User can correct an asset and see the correction reflected in
    search.

## 6. Phase 4 --- Connector system

### Tasks

-   Define connector frame representation and compatibility rules.
-   Implement rule-generated candidate connectors for simple modular
    parts.
-   Implement manual connector annotation.
-   Allow AI to suggest connector positions/types, but require review
    before approval.
-   Add debug visualization for connector frames.
-   Implement connector matching with position and orientation
    tolerances.
-   Add occupancy and compatibility checks.

### Required tests

-   Exact matching connector pair succeeds.
-   Position beyond tolerance fails.
-   Orientation beyond tolerance fails.
-   Incompatible types fail.
-   Duplicate IDs fail.
-   Connector frames transform correctly under asset placement rotation.
-   Unknown connector metadata does not imply compatibility.

### Acceptance criteria

-   User can inspect connector markers on a model.
-   A known pair of modular wall segments can be matched
    deterministically.
-   Uncertain connectors remain unapproved.

## 7. Phase 5 --- Building recipe and Composer

### Tasks

-   Add `building_recipe_v1.json` schema.
-   Implement recipe parser/validator.
-   Resolve asset IDs against the manifest.
-   Implement placement solver for:
    -   explicit transforms
    -   connector-to-connector alignment
    -   approved normalization transforms
-   Implement module placement and deterministic node naming.
-   Support a small set of assembly roles:
    -   structural wall segment
    -   wall corner
    -   door module
    -   window module
    -   floor/foundation
    -   roof
-   Do not assume a window is a hole or a separate insert; role is
    explicit in metadata/recipe.
-   Generate a preview scene without saving final prefab first.
-   Produce a composition report with unresolved constraints.

### Required tests

-   Valid recipe creates expected module transforms.
-   Unknown asset ID fails.
-   Missing required connector fails.
-   Conflicting occupied connectors fail.
-   Repeated modules receive stable unique IDs.
-   Composer does not mutate source resources.
-   Invalid composition is not saved as approved prefab.

### Acceptance criteria

-   Compose one small test building from known assets.
-   Re-run the same recipe and obtain the same transforms/node
    structure.
-   Report all warnings and rejected placements.

## 8. Phase 6 --- Godot Prefab Generator

### Tasks

-   Generate a reusable root `Node3D`.
-   Instance source scenes/resources rather than copying mesh data where
    possible.
-   Preserve material references.
-   Add collision nodes only according to explicit policy.
-   Optionally add connector debug nodes.
-   Save using Godot-native scene packing/saving APIs.
-   Store recipe ID, manifest revision, and generator version in
    metadata.
-   Save to the configured output root only.

### Required tests

-   Generated `.tscn` exists.
-   Generated scene can be loaded in a fresh scene tree.
-   Resource references resolve.
-   Node count matches recipe.
-   Source files remain unchanged.
-   Repeated generation is deterministic or produces a documented stable
    diff.

### Acceptance criteria

-   Open the generated prefab in Godot Editor.
-   No missing resources.
-   Building can be instanced into a separate test scene.

## 9. Phase 7 --- Validation and preview

### Tasks

-   Asset validation.
-   Connector validation.
-   Recipe validation.
-   Conservative AABB broad-phase overlap warnings.
-   Allow explicit overlap exemptions with reason.
-   Scene load validation.
-   Deterministic preview scene and camera.
-   Save PNG when rendering is available.
-   Save machine-readable validation report.
-   Distinguish `passed`, `failed`, and `unavailable` preview status.

### Required tests

-   A deliberately invalid recipe fails.
-   Intended trim/window-frame overlap can be exempted with reason.
-   Missing material/resource is reported.
-   Headless no-renderer case does not falsely claim preview success.
-   Scene-load failure is reported.

### Acceptance criteria

-   Each generated prefab has a validation report.
-   A preview is available on a supported renderer, or status clearly
    says unavailable.

## 10. Phase 8 --- Agent tool adapter

### Tasks

-   Implement tool router according to `AGENT_TOOL_SPEC.md`.
-   Validate every request against tool input schema.
-   Use stable asset/recipe IDs; do not accept arbitrary file paths
    except for an explicitly configured import operation.
-   Return consistent result envelope.
-   Add operation IDs and trace IDs.
-   Add timeouts and bounded result sizes.
-   Keep adapter transport separate from core services.
-   MCP is an acceptable transport, but do not assume a built-in Godot
    MCP server. If needed, use a small local bridge process that invokes
    the documented Godot CLI/editor script interface.

### Required tests

-   Invalid arguments rejected.
-   Unknown tool rejected.
-   Path traversal rejected.
-   Unknown asset IDs rejected.
-   Tool errors are structured and do not crash the service.
-   Tool results contain output IDs and report paths.

### Acceptance criteria

-   A test agent/client can scan, search, compose, validate, and
    generate a prefab using tools only.

## 11. First real asset-pack acceptance test

Use the user-provided Quaternius Downtown City MegaKit download.

Do not hardcode assumed model filenames, dimensions, or exact model
count. First scan the actual downloaded package and inspect its
license/readme metadata.

Test sequence: 1. Import source pack into a configured source root. 2.
Scan and generate manifest. 3. Browse at least 20 assets, if the pack
contains that many supported models. 4. Identify candidate
wall/door/window/roof assets. 5. Manually verify a small set of
candidate modules. 6. Annotate connector frames for the selected
modules. 7. Create a simple commercial-shop recipe. 8. Compose a draft.
9. Inspect connector debug visualization and preview. 10. Correct
annotations/recipe. 11. Generate final `.tscn`. 12. Reopen the scene and
run validation.

The first target is one reliable building, not a large number of random
buildings.

## 12. Final V1 acceptance checklist

-   [ ] Godot project opens and runs.
-   [ ] Source roots are configurable and path-safe.
-   [ ] Scanner supports GLB/GLTF and reports other format failures
    gracefully.
-   [ ] Analyzer extracts bounds, dimensions, transforms, meshes, and
    materials.
-   [ ] Stable IDs and incremental scan work.
-   [ ] Manifest schema validation works.
-   [ ] Hybrid classification works with AI disabled.
-   [ ] AI suggestions are validated and reviewable.
-   [ ] Manual corrections persist.
-   [ ] Connector frames can be viewed and edited.
-   [ ] Connector matching is deterministic.
-   [ ] Recipe schema validation works.
-   [ ] Composer builds one test building.
-   [ ] Prefab generator saves a reusable `.tscn`.
-   [ ] Validator creates a report.
-   [ ] Preview is generated or explicitly marked unavailable.
-   [ ] Agent tools operate through documented contracts.
-   [ ] No Blender, Docker, or dedicated GPU dependency.
-   [ ] No source assets are modified.

## 13. Codex execution protocol

At the start of each phase: 1. Read the relevant architecture and
tool-contract sections. 2. Inspect the current repository; do not
overwrite existing user work. 3. Propose a short implementation plan. 4.
Implement only the current phase. 5. Run tests and report exact
commands/results. 6. List changed files. 7. List known limitations and
next phase prerequisites. 8. Stop and ask for approval if a design
decision changes a public schema or tool contract.

Codex must not mark a phase complete based on code generation alone. It
must provide test evidence.
