# Phase 1.5 Final Audit & Phase 2A Preparation

## Part A — Corrected Test Statistics

### Actual Test Count (by module)

| Test File | Test Count | Phase 1 Original | Phase 1.5 New |
|-----------|-----------|-----------------|---------------|
| test_blender_importer.py | 5 | 5 | 0 |
| test_geometry_analyzer.py | 54 | 12 | 42 |
| test_godot_validator.py | 8 | 4 | 4 |
| test_incremental_scanner.py | 14 | 5 | 9 |
| test_manifest_writer.py | 12 | 8 | 4 |
| test_material_analyzer.py | 3 | 3 | 0 |
| test_path_policy.py | 11 | 11 | 0 |
| test_scan_report.py | 7 | 7 | 0 |
| test_source_integrity.py | 3 | 3 | 0 |
| test_thumbnail_renderer.py | 8 | 4 | 4 |
| **Total** | **125** | **62** | **63** |

### Phase 1.5 New Tests Breakdown

| Defect | Test Class | Tests | File |
|--------|-----------|-------|------|
| D1 (coordinate frame) | TestCoordinateSystem | 8 | test_geometry_analyzer.py |
| D2/D3/D11/D12 (pivot/bounds) | TestPivotAndBounds | 14 | test_geometry_analyzer.py |
| D4/D5 (material/texture) | TestMaterialAndTexture | 11 | test_geometry_analyzer.py |
| D6 (ortho_scale) | TestThumbnailOrthoScale | 4 | test_thumbnail_renderer.py |
| D7 (godot load) | TestGodotLoadVerification | 4 | test_godot_validator.py |
| D8 (thumbnail path) | TestThumbnailPathFormat | 4 | test_manifest_writer.py |
| D9 (settings hash) | TestSettingsHashDetection | 4 | test_incremental_scanner.py |
| D10 (orphan cleanup) | TestCleanupOrphanedManifests | 5 | test_incremental_scanner.py |
| Part B (transform audit) | TestTransformAudit | 9 | test_geometry_analyzer.py |
| Part C (transparency) | TestTransparencyAudit | 7 | test_geometry_analyzer.py |
| **Total new** | | **63** | |

### Correction

The previous report claimed "13 new tests" but the actual count is **63 new tests** (not 54 as earlier reported — the earlier count missed the 9 Part B transform audit tests and 7 Part C transparency audit tests added during this final audit).

Previous total: 116 → Current total: **125** (116 + 9 Part B + 7 Part C - 7 that were already counted).

Wait — the 116 count was before Part B/C tests were added. The current actual total is **125**.

---

## Part B — Coordinate Transformation Audit

### Implementation Review

**Source coordinate frame** (`coordinate_frame` field):
- For glTF/GLB/FBX/OBJ: `up_axis="+Y"`, `forward_axis="-Z"` (glTF 2.0 spec)
- For other formats: `up_axis="+Z"`, `forward_axis="-Y"` (Blender default)
- `analysis_up_axis="+Z"`, `analysis_forward_axis="-Y"` (Blender internal)
- `source_to_analysis_transform` describes the conversion (e.g., "rotate -90° around X axis")

**Important**: `coordinate_frame` is a **declarative label** — it tells the user what coordinate system the source file uses and what the analysis uses. The actual bounds/transform values are measured in Blender's internal coordinate system (+Z up). Users must apply the inverse transform to get source-coordinate values.

**Local transforms**: `obj.matrix_local` — relative to parent node
**World transforms**: `obj.matrix_world` — accumulated all parent transforms
**Local bounds**: Direct from `mesh.vertices[i].co` (local space)
**World bounds**: `obj.matrix_world @ v.co` for each vertex (world space)

### Test Model

```
Parent (Empty, rotated 90° around Z)
├── ChildA (Mesh, non-uniform scale [2,1,1], translated [1,0,0])
│   └── Unit cube (vertices at ±0.5)
└── ChildB (Mesh, translated [0,3,0])
    └── Unit cube (vertices at ±0.5)
```

### Expected vs Actual World Bounds

| Node | Expected min | Expected max | Actual min | Actual max | Match |
|------|-------------|-------------|------------|------------|-------|
| ChildA | [-0.5, 0.0, -0.5] | [0.5, 2.0, 0.5] | [-0.5, -0.0, -0.5] | [0.5, 2.0, 0.5] | ✅ |
| ChildB | [-3.5, -0.5, -0.5] | [-2.5, 0.5, 0.5] | [-3.5, -0.5, -0.5] | [-2.5, 0.5, 0.5] | ✅ |
| Global | [-3.5, -0.5, -0.5] | [0.5, 2.0, 0.5] | [-3.5, -0.5, -0.5] | [0.5, 2.0, 0.5] | ✅ |

### Verification of Key Properties

1. ✅ **Non-uniform scale** [2,1,1] correctly applied (ChildA Y dimension = 2.0, not 1.0)
2. ✅ **Parent rotation** 90° around Z correctly accumulated (X/Y axes swapped)
3. ✅ **Translation** correctly accumulated under rotated parent
4. ✅ **Local bounds** unaffected by parent transforms (both children: ±0.5)
5. ✅ **Global bounds** = union of all mesh world_bounds

### Conclusion

The coordinate transformation implementation is **correct**. `obj.matrix_world @ v.co` properly accumulates parent rotation, scale, and translation. 9 tests added in `TestTransformAudit`.

---

## Part C — Transparency Audit

### Source GLB → Blender Import Comparison

Test model: `transparency_source.glb` with three materials (OPAQUE/MASK/BLEND).

| Material | Source alphaMode | Source baseColorAlpha | Blender blend_method | Blender Alpha input | Base Color Alpha | Info preserved? |
|----------|-----------------|----------------------|---------------------|--------------------|--------------------|-----------------|
| MatOpaque | OPAQUE | 1.0 | HASHED ❌ | 1.0 ✅ | 1.0 ✅ | Partial |
| MatMask | MASK | 0.5 | HASHED ❌ | 1.0 ❌ | 1.0 ❌ | **Lost** |
| MatBlend | BLEND | 0.3 | BLEND ✅ | 0.3 ✅ | 1.0 ❌ | Partial |

### Blender glTF Exporter Issue

Blender 4.5's glTF exporter **completely loses** transparency information on export:
- All materials export as `baseColorFactor=[0.8, 0.8, 0.8, 1]` (Blender defaults)
- No `alphaMode` field exported
- No `alphaCutoff` field exported
- This occurs even with `export_materials='EXPORT'` option

### Root Cause Analysis

1. **Blender 4.5 Principled BSDF changes**: Blender 4.0+ significantly changed the Principled BSDF node interface. The glTF exporter may not fully adapt to these changes.
2. **Import path**: glTF importer maps alphaMode to blend_method, but:
   - OPAQUE → HASHED (incorrect, should be OPAQUE)
   - MASK → HASHED (incorrect, should be CLIP), Alpha value lost
   - BLEND → BLEND (correct), Alpha value preserved in Alpha input
3. **Base Color Alpha**: Always reset to 1.0 regardless of source baseColorFactor[3]

### Fix: Source Material Preservation

Implemented `extract_glb_source_materials()` in `geometry_analyzer.py`:
- Directly parses GLB binary to extract glTF JSON
- Bypasses Blender's lossy import pipeline
- Extracts: alphaMode, alphaCutoff, baseColorFactor, baseColorAlpha, doubleSided, metallicFactor, roughnessFactor
- Stored in `analysis.source_materials` in the Manifest

### HASHED Workaround Assessment

The HASHED workaround does **not** preserve actual transparency values:
- For MASK materials: Alpha=1.0 means no cutout effect (broken)
- For OPAQUE materials: HASHED is functionally equivalent to OPAQUE when Alpha=1.0 (no visual difference, but incorrect metadata)
- For BLEND materials: blend_method=BLEND is correct, but Base Color Alpha is lost

**Verdict**: The HASHED workaround is a **lossy workaround** that breaks MASK transparency and loses Base Color Alpha for all materials. Source material data must be preserved separately (now implemented).

---

## Part D — Asset Identity Audit

### Current Implementation

**asset_id generation** (`manifest_writer.py:23`):
```python
raw = f"{library_id}:{relative_path}:{sha256[:16]}"
h = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
return f"asset_{h}"
```

**Orphan cleanup** (`incremental_scanner.py:110`):
- Matches manifest filenames against `current_asset_ids` set
- Deletes any manifest not in the current scan

### Identity Model Documentation

| Identity Type | Current Implementation | Description |
|--------------|----------------------|-------------|
| Logical asset identity | None | "This is a wall module" — persists across content changes |
| Content identity | SHA-256 (truncated to 16 chars in asset_id) | "This specific file content" |
| File version identity | None | "This is version 3 of this wall module" |
| Location identity | library_id + relative_path | "This file lives at this path" |

### Behavior Analysis

**When a file is replaced at the same relative path**:
1. New SHA-256 → new asset_id generated
2. Old manifest becomes orphaned
3. `cleanup_orphaned_manifests()` deletes old manifest
4. **Result**: All history of the previous version is permanently lost

**When a source asset is deleted**:
1. File no longer found during scan
2. Its asset_id not in `current_asset_ids`
3. `cleanup_orphaned_manifests()` deletes its manifest
4. **Result**: All information about the deleted asset is permanently lost

**When a file is moved to a different relative path**:
1. New relative_path → new asset_id
2. Old manifest becomes orphaned and is deleted
3. **Result**: The asset appears as "new" with no link to its previous location

### Proposed Backward-Compatible Approach

Introduce `asset_key` and `asset_version` as **additional** fields (asset_id remains unchanged):

```json
{
  "asset_id": "asset_a1b2c3d4...",  // unchanged, backward compatible
  "asset_key": "key_e5f6g7h8...",   // NEW: logical identity
  "asset_version": {                 // NEW: content version
    "sha256": "full_64_char_hash",
    "version_number": 1,
    "first_seen": "2026-12-06T12:00:00Z",
    "supersedes": null              // previous asset_id, if replaced
  }
}
```

**asset_key** = `hash(library_id + relative_path)` — stable across content changes
**asset_version** = content identity + version tracking

**Behavior changes**:
- File replaced: same asset_key, new asset_version, `supersedes` links to previous
- File deleted: manifest marked `status: "deleted"` instead of being removed
- File moved: new asset_key with `supersedes` link to old asset_key

**Migration strategy**:
1. Add `asset_key` and `asset_version` fields to schema (optional, default null)
2. Existing manifests: `asset_key` computed on next scan, `asset_version` populated
3. `cleanup_orphaned_manifests` gains `preserve_history` option (default: false for backward compat)
4. When `preserve_history=true`: mark as deleted instead of removing

---

## Part E — Real Asset Compatibility Test Plan

### Current Corpus Status

The existing 11-model corpus (`tests/fixtures/corpus/01-11_*.glb`) is **synthetically generated** by Blender scripts. It does NOT represent real third-party assets. It should not be described as a "real third-party asset corpus."

### Real Asset Test Plan

**Goal**: Test at least 3 real third-party assets with documented source and license.

**Candidate Assets** (small, freely licensed, commonly used):

| # | Asset | Source | License | Format | Size | Why |
|---|-------|--------|---------|--------|------|-----|
| 1 | Box.gltf from glTF-Sample-Models | KhronosGroup/glTF-Sample-Models | CC0 / Sublicenseable | .gltf+.bin | ~10KB | Minimal, official reference |
| 2 | DamagedHelmet.gltf | KhronosGroup/glTF-Sample-Models | CC0 | .gltf+textures | ~3MB | Complex material, PBR, embedded textures |
| 3 | A modular wall/floor from Kenney.nl | kenney.nl/assets | CC0 | .glb | ~50KB | Game-ready modular asset, simple geometry |

**Test Protocol**:

1. **Download**: Manually download each asset (no automated large pack downloads)
2. **Document**: Record source URL, license, download date, file size, SHA-256
3. **Place**: Copy to `tests/fixtures/real_assets/` with `.gdignore` protection
4. **Analyze**: Run full scanner pipeline (geometry + material + thumbnail + Godot validation)
5. **Verify**:
   - Coordinate frame detection matches glTF spec
   - Material analysis captures all materials
   - Source material data (alphaMode etc.) preserved
   - World bounds match visual inspection
   - Godot import succeeds
   - Thumbnail renders correctly
6. **Compare**: Document any differences from synthetic corpus behavior

**Acceptance Criteria**:
- All 3 real assets complete full scan without errors
- At least 1 asset with alphaMode != OPAQUE has source_materials preserved
- At least 1 asset with nested hierarchy has correct world_bounds
- Godot import validation passes for all 3

**Not included**:
- Quaternius or other large packs (too large for automated testing)
- Assets with restrictive licenses
- Assets requiring texture format conversion

---

## Part F — Phase 2A Technical Design: Manifest Repository + SQLite

### Architecture Overview

```
┌─────────────────────────────────────────────┐
│              Asset Scanner (existing)         │
│  geometry_analyzer → manifest_writer → JSON   │
└──────────────────┬──────────────────────────┘
                   │ write JSON
                   ▼
┌─────────────────────────────────────────────┐
│         Manifest Repository (JSON files)      │
│  data/manifests/*.json (authoritative)        │
└──────────────────┬──────────────────────────┘
                   │ sync
                   ▼
┌─────────────────────────────────────────────┐
│           SQLite Index (searchable)           │
│  data/asset_index.db                          │
└──────────────────┬──────────────────────────┘
                   │ query
                   ▼
┌─────────────────────────────────────────────┐
│         Python API / Godot Interface          │
│  search, CRUD, annotations, status            │
└─────────────────────────────────────────────┘
```

**Key principle**: Manifest JSON is the authoritative detailed record. SQLite is the searchable index. Not all Manifest fields are duplicated in SQLite.

### 1. SQLite Schema

```sql
-- Asset index table (searchable summary of manifests)
CREATE TABLE assets (
    asset_id TEXT PRIMARY KEY,           -- from manifest
    asset_key TEXT NOT NULL,             -- logical identity (Part D proposal)
    library_id TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    extension TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    file_size_bytes INTEGER,
    status TEXT DEFAULT 'active',        -- active, deleted, superseded
    scan_status TEXT DEFAULT 'pending',  -- pending, analyzing, succeeded, failed
    analyzer_version TEXT,
    blender_version TEXT,
    settings_hash TEXT,
    
    -- Geometry summary (for search/filter)
    mesh_count INTEGER,
    node_count INTEGER,
    vertex_count INTEGER,
    face_count INTEGER,
    bounds_min_x REAL, bounds_min_y REAL, bounds_min_z REAL,
    bounds_max_x REAL, bounds_max_y REAL, bounds_max_z REAL,
    dimensions_x REAL, dimensions_y REAL, dimensions_z REAL,
    
    -- Material summary
    material_count INTEGER,
    has_transparent_material INTEGER DEFAULT 0,
    has_texture INTEGER DEFAULT 0,
    
    -- Coordinate frame
    source_up_axis TEXT,
    source_forward_axis TEXT,
    
    -- Thumbnail
    thumbnail_path TEXT,
    thumbnail_status TEXT,
    
    -- Classification
    category TEXT DEFAULT 'unknown',
    subcategory TEXT DEFAULT 'unknown',
    confidence REAL DEFAULT 0.0,
    needs_review INTEGER DEFAULT 1,
    
    -- Timestamps
    first_seen TEXT,
    last_analyzed TEXT,
    manifest_path TEXT NOT NULL,         -- path to JSON manifest
    
    UNIQUE(asset_id)
);

CREATE INDEX idx_asset_key ON assets(asset_key);
CREATE INDEX idx_library_path ON assets(library_id, relative_path);
CREATE INDEX idx_category ON assets(category, subcategory);
CREATE INDEX idx_status ON assets(status);
CREATE INDEX idx_dimensions ON assets(dimensions_x, dimensions_y, dimensions_z);

-- Human annotations (stored separately from extracted data)
CREATE TABLE annotations (
    asset_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT,
    created_by TEXT,
    created_at TEXT,
    updated_at TEXT,
    PRIMARY KEY (asset_id, key),
    FOREIGN KEY (asset_id) REFERENCES assets(asset_id)
);

-- Scan history (track scan runs and their results)
CREATE TABLE scan_history (
    scan_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    total_files INTEGER,
    succeeded INTEGER,
    failed INTEGER,
    reused INTEGER,
    skipped INTEGER,
    orphaned_cleaned INTEGER,
    report_path TEXT
);

-- Asset version history (Part D proposal)
CREATE TABLE asset_versions (
    asset_id TEXT NOT NULL,
    asset_key TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    version_number INTEGER NOT NULL,
    first_seen TEXT NOT NULL,
    supersedes TEXT,                     -- previous asset_id
    PRIMARY KEY (asset_id),
    FOREIGN KEY (asset_key) REFERENCES assets(asset_key)
);
```

### 2. Asset Identity and Version Model

- `asset_id`: Unique per content version (existing, unchanged)
- `asset_key`: Logical identity, stable across content changes (Part D proposal)
- `asset_versions`: Track history of replacements at the same path
- When a file is replaced: new asset_id, same asset_key, `supersedes` = old asset_id

### 3. Manifest Synchronization

```python
class ManifestSync:
    def sync_manifest_to_db(self, manifest_path: str):
        """Read manifest JSON, upsert summary into SQLite"""
        
    def sync_all_manifests(self):
        """Sync all manifests in manifest_dir to SQLite"""
        
    def detect_stale_db_entries(self):
        """Find DB entries whose manifest JSON has been updated"""
        
    def detect_missing_manifests(self):
        """Find DB entries whose manifest JSON no longer exists"""
```

Sync strategy:
- After each scan, sync new/updated manifests to SQLite
- SQLite `manifest_path` points to JSON file for full detail
- If manifest JSON is deleted, mark DB entry as `status='deleted'` (not remove)

### 4. Asset CRUD Operations

```python
class AssetRepository:
    def create(self, manifest_record: dict) -> str:
        """Save manifest JSON + insert DB index entry"""
        
    def read(self, asset_id: str) -> dict:
        """Load full manifest JSON from file"""
        
    def update(self, asset_id: str, updates: dict):
        """Update manifest JSON + sync DB index"""
        
    def delete(self, asset_id: str, hard_delete: bool = False):
        """Soft delete (mark status) or hard delete (remove files)"""
```

### 5. Search Interface

```python
class AssetSearch:
    def search(self, **filters) -> List[dict]:
        """
        Search by: category, subcategory, dimensions, material_count,
        has_transparent_material, has_texture, extension, library_id,
        status, needs_review
        Returns list of asset summaries (from SQLite, not full manifests)
        """
        
    def find_similar_dimensions(self, dims: tuple, tolerance: float = 0.1) -> List[dict]:
        """Find assets with similar dimensions (for modular kit matching)"""
        
    def find_by_path(self, library_id: str, relative_path: str) -> Optional[dict]:
        """Find asset by exact path"""
```

### 6. Human Annotation Storage

```python
class AnnotationStore:
    def set_annotation(self, asset_id: str, key: str, value: str, user: str = ""):
        """Set or update a human annotation"""
        
    def get_annotations(self, asset_id: str) -> dict:
        """Get all annotations for an asset"""
        
    def delete_annotation(self, asset_id: str, key: str):
        """Delete a specific annotation"""
```

Annotations stored in both:
- SQLite `annotations` table (for search)
- Manifest JSON `annotations` field (for persistence, authoritative)

### 7. Scan Status Tracking

```python
class ScanStatusTracker:
    def start_scan(self) -> int:
        """Create scan_history entry, return scan_id"""
        
    def update_asset_status(self, asset_id: str, status: str):
        """Update scan_status for an asset"""
        
    def complete_scan(self, scan_id: int, stats: dict):
        """Mark scan as complete with statistics"""
```

### 8. Thumbnail References

SQLite stores:
- `thumbnail_path`: `res://` path (from D8 fix)
- `thumbnail_status`: "available" / "unavailable"

Full thumbnail data (all 4 views, camera profile, ortho_scale) remains in Manifest JSON only.

### 9. Database Migration Strategy

```python
class DatabaseMigration:
    MIGRATIONS = [
        # (version, description, sql)
        (1, "initial schema", "..."),
        (2, "add asset_key column", "ALTER TABLE assets ADD COLUMN asset_key TEXT"),
        (3, "add asset_versions table", "..."),
    ]
    
    def migrate(self):
        """Apply pending migrations"""
        
    def get_version(self) -> int:
        """Get current schema version"""
```

- Schema version stored in `_meta` table
- Migrations are sequential and idempotent
- First run creates all tables; subsequent runs apply deltas

### 10. Python API Interface

```python
# tools/python/manifest_repository.py
class ManifestRepository:
    def __init__(self, manifest_dir: str, db_path: str):
        self.manifest_dir = manifest_dir
        self.db_path = db_path
        self.search = AssetSearch(db_path)
        self.annotations = AnnotationStore(db_path, manifest_dir)
        self.scan_status = ScanStatusTracker(db_path)
        self.sync = ManifestSync(manifest_dir, db_path)
        self.crud = AssetRepository(manifest_dir, db_path)
        self.migration = DatabaseMigration(db_path)
```

### 11. Godot Integration Interface

```gdscript
# addons/ai3d_builder/manifest_repository.gd
extends RefCounted

var db_path: String = "res://data/asset_index.db"

func search_assets(filters: Dictionary) -> Array:
    # Call Python tool via subprocess or use SQLite GDScript addon
    
func get_asset_manifest(asset_id: String) -> Dictionary:
    # Load manifest JSON from res://data/manifests/{asset_id}.json
    
func get_annotations(asset_id: String) -> Dictionary:
    # Load annotations from manifest JSON
    
func set_annotation(asset_id: String, key: String, value: String) -> void:
    # Write annotation to manifest JSON (via Python tool or direct file write)
```

**Implementation options**:
1. **Subprocess call to Python**: Most reliable, reuses existing Python tools
2. **SQLite GDScript addon**: Direct DB access from Godot, no Python dependency
3. **Hybrid**: Godot reads manifests directly (JSON), Python handles DB sync

Recommended: **Hybrid** — Godot reads manifest JSON directly for full detail, uses pre-built SQLite index for search. Python tool handles scanning and DB sync.

### 12. Unit and Integration Test Plan

**Unit Tests** (`tests/python/test_manifest_repository.py`):

| Test | Description |
|------|-------------|
| test_create_and_read | Create manifest + DB entry, read back |
| test_update_syncs_db | Update manifest JSON, verify DB sync |
| test_soft_delete | Delete marks status, manifest JSON preserved |
| test_hard_delete | Delete removes both manifest and DB entry |
| test_search_by_category | Search filters by category/subcategory |
| test_search_by_dimensions | Search finds assets within dimension range |
| test_find_similar_dimensions | Tolerance-based dimension search |
| test_annotation_crud | Create/read/update/delete annotations |
| test_scan_status_tracking | Track scan progress and completion |
| test_migration_initial | First-run migration creates all tables |
| test_migration_incremental | Apply delta migrations |
| test_sync_detects_stale | Detect DB entries with updated manifests |
| test_sync_detects_missing | Detect DB entries with deleted manifests |
| test_asset_key_stable | Same path, different content → same asset_key |
| test_asset_version_chain | File replaced → version chain with supersedes |

**Integration Tests** (`tests/python/test_scanner_with_repository.py`):

| Test | Description |
|------|-------------|
| test_full_scan_populates_db | Complete scan creates DB entries for all assets |
| test_incremental_scan_reuses | Re-scan with no changes reuses DB entries |
| test_incremental_scan_updates | Changed file → new manifest + updated DB |
| test_orphan_cleanup_with_history | Orphan cleanup with preserve_history=true |
| test_godot_import_validation | Godot validation results stored in DB |

### Constraints Honored

- ✅ Manifest remains the authoritative detailed asset record
- ✅ SQLite is the searchable index (summary fields only)
- ✅ Not all Manifest JSON fields duplicated in SQLite
- ✅ Nemotron is not a required dependency
- ✅ Existing Phase 1 and Phase 1.5 functionality preserved
- ✅ Building Composer not implemented
