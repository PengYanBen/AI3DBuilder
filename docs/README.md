# AI 3D Environment Builder V1 --- Codex handoff

## Files

-   `ARCHITECTURE.md`: system boundaries, data flow, coordinate
    contract, validation strategy.
-   `DEVELOPMENT_PLAN.md`: phased implementation plan and acceptance
    criteria.
-   `AGENT_TOOL_SPEC.md`: agent-facing tool contracts and operating
    procedure.
-   `schemas/asset_manifest_v1.json`: JSON Schema for analyzed asset
    records.

## How to start with Codex

1.  Open this folder as the workspace (or copy the documents into the
    project repository).
2.  Ask Codex to read all four documents.
3.  Ask it to implement **Phase 0 only** from `DEVELOPMENT_PLAN.md`.
4.  Review the generated project and run its smoke test.
5.  Continue phase by phase. Do not ask Codex to implement all phases in
    one pass.

## Important

-   Confirm the exact Godot 4.x version before implementation.
-   No Blender or Docker dependency is required.
-   Put the downloaded Quaternius pack under a configured source root;
    do not assume filenames or dimensions.
-   The `example.invalid` schema `$id` is a placeholder identifier, not
    a live URL.
-   The first acceptance target is one validated shop prefab, not a
    whole city.
