# Planning: Unified UI

One window for the whole job, from a raw province to printable STLs, in place of
two programs joined by a folder.

**Status:** in progress. `UI_terrainprint.py` hosts both editors, with a project
folder. What is built differs from Phases 0 to 3 below:

- The window opens on a start page listing the projects in `Projects/` and any
  opened from elsewhere, with New Project and Open Folder.
- Inputs (provinces, surrounding regions, GeoTIFF) are named on a project page
  and drawn on its map. They are recorded by path in `<project>/project.json`.
- **Clean Up** opens a province in the embedded editor, a page rather than a tab.
  Saves go to `<project>/cleaned/` with no dialog, and import is hidden there.
- **Save & Return** and **Discard & Return** show the land removed and added against the original.
- `LIB_project_state.py` tracks Raw, Cleaned and Missing so far. There are no
  hashes yet, because nothing is built from the cleaned files.
- The wrapper and the standalone editor each prompt about unsaved edits.

- **Build STLs** opens the terrain editor as a page, built on first use and
  closed with the project. The project supplies its regions and DEM, so its
  import buttons are hidden.
- **Back to Project** saves `borders/` with `sources.json`, the SHA-256 of each
  file read. A changed province keeps the old borders in use and is named on the
  page until **Reload Provinces**, which defines them again and puts the hand
  work back (`LIB_border_carry.py`). Misfits are kept in red.

The VisPy check in Phase 1 passed on a real display: the preview drew after a
scene change on a hidden page, and after switching away and back.

Not built yet: per-province Built and out-of-date states (Phase 2), and a shared
print scale (Phase 4). The terrain page reads the scale when it opens.

## 1. The gap today

`UI_island_editor.py` and `UI_terrain_editor.py` are separate programs. The only
link between them is a folder, `Data/JSonProvinces-Cleaned`, and the person
moving files through it. Reading the code, that costs:

| Problem | Where | What happens |
|---|---|---|
| Nothing shows where the project stands | no code holds this | Which of the 13 provinces are cleaned, or built from the latest edit, is carried in your head. |
| A saved edit doesn't reach the build | `add_regions` reads a file once | The terrain editor keeps using the old shape until the province is added again by hand. |
| Adding a province again drops the borders | `_regions_changed` sets `self.borders = None` | Fixing one coastline loses every connector and split not yet saved. |
| Unsaved edits can be lost silently | `IslandEditor.closeEvent`, `import_geojson` | Closing the window or opening another file gives no prompt, and import clears the undo stack. |
| A dialog on every province | `import_geojson`, `save_geojson` | 13 provinces mean 26 dialogs, each time round. |
| Surrounding regions start in the wrong folder | `_regions_dir` serves both roles | The dialog opens on the cleaned folder, but the US states live in `JSon-Provinces-Orig`. |
| The print scale is set in one window only | `print.scale` is on the island editor's scale box | The terrain editor has no control for it and picks it up when it starts. |

## 2. Decision: a shell that hosts both editors

Add a new window, `UI_terrainprint.py`, that embeds `IslandEditor` and
`TerrainEditorTester` unchanged as two pages, and put the missing piece beside
them: a province panel backed by a new library that knows each province's state.

Rejected:

- **Merge the two classes.** Together they are 280 methods and about 5,200 lines
  of class body, with 19 test files built on them. Only one method is identical
  between them, so a merge would remove little duplication and put two heavily
  corrected windows at risk.
- **A launcher that opens both.** It adds a button and fixes nothing in section 1.
- **A new application from scratch.** The `app/` package was this, and it was
  removed as dead code in `31ad1cd`. `docs/UI_GUIDE.md` also records why the
  existing windows are the way they are, and a rewrite would relearn that.

### Why embedding is safe

The main risk was the keyboard. The windows claim the same keys (`S`, `B`, `D`,
`E`, `Ctrl+S`, `Ctrl+O`, `Ctrl+Z`), and the UI Guide warns that Qt fires neither
shortcut when a key is ambiguous.

A prototype embedded both real windows in one `QTabWidget` and pressed those
keys on each page:

- Every key reached only the visible page, with no ambiguous activations.
- All three terrain tabs behaved the same embedded as standalone.
- Both windows built in under 0.1 s, after about 2.2 s of imports, so startup
  needs no lazy loading.

**Not covered:** it ran on Qt's offscreen platform, where OpenGL is unavailable.
The VisPy 3D preview inside a hidden page must be checked on a real display
first; that check is the opening task of Phase 1.

## 3. The window

```
┌───────────────┬──────────────────────────────────────────────┐
│ Provinces     │ [ Clean ]  [ Build ]                         │
│               ├──────────────────────────────────────────────┤
│ ● Alberta     │                                              │
│ ◐ BC          │   the island editor, or the terrain editor   │
│ ○ Manitoba    │   with its Import · Borders · STL tabs,      │
│ ⚠ Nova Scotia │   exactly as they are today                  │
│   …           │                                              │
│ [Edit] [Build]│                                              │
└───────────────┴──────────────────────────────────────────────┘
```

- **Double-click a province** to open it on Clean, with no dialog. Any unsaved
  edits prompt first.
- **Save** writes to the cleaned folder under the same name, with no dialog. Save
  As stays available.
- **Build** on the panel adds the checked provinces and the US surrounding
  regions, then switches to the Build page.
- **The panel collapses**, because the UI Guide's rule is that the map takes the
  slack. Its width is fixed and measured from the font (Guide section 11).
- **The status never relies on colour alone:** each state has a symbol and a word.

### Province states

| State | Meaning |
|---|---|
| Raw | No cleaned file yet |
| Editing | Open on Clean with unsaved changes |
| Cleaned | Cleaned file exists, not yet in a build |
| Borders out of date | Cleaned file differs from what the borders were built from |
| STL out of date | Cleaned file or map settings differ from what the STL was built from |
| Built | STL matches the current file and settings |

## 4. How the pieces connect

**The file stays the handoff.** Save writes the cleaned GeoJSON and the build reads
it, so the panel's status, the standalone editors and the tests all describe the
same thing. The province's identity is its file stem, which both editors already
use (`CAN_Nova Scotia`).

**New library: `lib/LIB_project_state.py`.** No Qt, and it takes paths and settings
as arguments like every other library. `province_states(...)` returns one record
per province.

**Staleness comes from a content hash, not timestamps,** which a copy or a checkout
would change. Each build records the SHA-256 of the cleaned file it used:

- `borders_settings.json` gains `sources: {name: hash}`.
- `<province>.frame.json` gains `source_sha256`, beside the settings that
  `frame_matches_config` already checks.

Files written before this have no hash and show as "unknown" rather than out of
date. Rebuilding fills it in.

**A changed province never wipes the borders.** Build shows a banner naming the
province, and the old borders stay usable until **Define** is pressed. Connectors
and splits are saved first, then reapplied after Define and held to
`LIB_connector_rules`; any that no longer fit are flagged for review.

## 5. Phases

Each phase is usable on its own and ends with the full suite passing. The two
standalone editors keep working throughout.

### Phase 0: seams in the editors (small)
No visible change except the prompt.
- Island editor: split `open_path(path)` and `save_to(path)` out of the dialogs.
- Island editor: add a `document_saved(path)` signal and a `dirty` property.
- Island editor: prompt on unsaved edits, at close and at import.
- Terrain editor: add `reload_region(path)`, which swaps a shape without clearing
  the borders, and split a `shutdown()` out of `closeEvent`.

The unsaved-edits prompt is worth having even if nothing else here is built.

### Phase 1: the shell (small)
- Check the 3D preview on a real display, in a hidden page and after switching back.
- Add `UI_terrainprint.py` with the two pages and no province panel yet.
- Closing asks about unsaved edits, then shuts down both editors: child windows get
  no `closeEvent` of their own, and destroying a running worker crashes (Guide
  section 13).
- Port the prototype into `tests/test_unified_ui.py`.

Done when: every shortcut works page by page, and closing during a stress run or a
build doesn't crash.

### Phase 2: province panel (medium)
- Add `LIB_project_state.py` with its tests, and the hashes in both sidecar files.
- Add the panel, refreshing on `document_saved`, on build completion and on focus.

Done when: the panel shows the true state of all 13 provinces and a changed file
marks exactly that province out of date.

### Phase 3: handoffs (medium)
- Open and Save without dialogs.
- Build from the panel, including surrounding regions.
- The out-of-date banner, and reapplying saved connectors and splits.

Done when: editing one coastline, rebuilding and getting a fresh STL takes no file
dialogs and loses no hand-placed connector that still fits.

### Phase 4: shared settings (small)
- Show the print scale on the shell and push changes to both pages.
- A scale change marks STLs out of date through the existing frame check.
- Update `docs/UI_GUIDE.md`: "no key is claimed twice" becomes "per page", and the
  shell's own keys are claimed in one table.

### Phase 5: documentation (small)
- Make the shell the Quick Start's single command, and update the Usage Guide.
- Keep `UI_island_editor.py` and `UI_terrain_editor.py` as direct entry points.

## 6. Testing

- The 19 existing editor test files should pass unchanged. If they need edits,
  stop and find out why.
- `LIB_project_state`: pure unit tests over `tmp_path`, one for each state and one
  for a missing or old sidecar.
- Shell: page-by-page key routing, a table test that the shell's keys clash with
  neither page, save-to-panel refresh, and close during a running worker.
- One end-to-end test on a small synthetic DEM: edit, save, see "out of date",
  rebuild, see "Built".
- By hand before each merge: the 3D preview on a real display, because CI can't.

## 7. Risks

| Risk | Mitigation |
|---|---|
| VisPy fails in a hidden page | Checked first in Phase 1. Fallback: build the 3D scene on first visit to Build. |
| Reapplied connectors land in the wrong place | Held to the connector rules and flagged, never moved silently. |
| Both pages hold large geometry at once | Measure with a full national session in Phase 3. |
| Both pages write `project_config.local.json` | `update_local` re-reads the file and merges each value, so both can write. Only `print.scale` is contested in meaning, and Phase 4 gives it one owner. |
| A second window of the same project is open | Out of scope; the file handoff means last save wins. |

## 8. Decisions taken

These are the plan's defaults; say so if any should change.

1. **Entry point:** `UI_terrainprint.py`, matching the repository's name.
2. **Standalone editors stay,** because they cost almost nothing to keep and are
   useful for focused work.
3. **Saved borders are never rebuilt automatically.** Define stays a deliberate
   step, because it can take time and moves things.
4. **The DEM stays a manual import** in the Build page. Remembering the last one is
   a later addition.

## 9. Out of scope

- Moving to one canvas or one undo stack across pages.
- Sharing helpers such as `MapToolbar` between the editors. The two differ, and the
  UI Guide copies some constants deliberately; revisit once the shell has settled.
- Flattening Clean and Build into a single row of tabs. The terrain tabs share one
  map, so this is a restructure rather than a layout change.
- Non-Windows platforms, and packaging as an installer.
