# Finding where a piece will break with `LIB_stress_points`

`lib/LIB_stress_points.py` finds the **necks** in a province: the narrow places
that hold two larger pieces of land together. It weighs what each one holds up
and says which are too thin for their load.

That is a different question from *where is the land thin?*, which
`LIB_thin_features` answers. Nova Scotia has 338 patches under 1 mm wide, and
only one of them holds anything up. A 1 mm neck carrying a large peninsula can
pass a width test and still snap when the piece is lifted. Width is a property
of a place; stress is a property of a place **and everything it holds up**.

The design and its measurements are in
[PLANNING_STRESS_POINTS.md](PLANNING_STRESS_POINTS.md). This page is about
using it.

---

## Where you meet it

**In the island editor.** The side panel's **Stress** group: press **Show** to
measure the province, and the necks are ringed on the map, coloured by
severity. **Worst neck** zooms to the worst one, and the number box hides necks
below a severity. After every edit the stress is measured again, re-doing only
the part of the province the edit could reach, and the status line says what
that cost. See the [Usage Guide](USAGE_GUIDE.md#read-the-side-panel).

**In the harness.** `harnesses/UI_stress_points.py` is a window for this library
on its own: it shows the width field, the necks and the land each one holds,
lets you brush land on and off to watch the answer change, saves the necks as
GeoJSON, and saves the settings for the island editor to use. See its
docstring.

---

## Reading a neck

Each neck reports:

| Field | Meaning |
|---|---|
| `throat_mm` | How wide the neck is at its narrowest, in printed mm. |
| `load_mm2` | The printed area it holds up: the lighter of the two sides. |
| `needed_mm` | How wide a neck that load wants. |
| `severity` | `needed_mm / throat_mm`. **1.0 is marginal**; above 1 the neck is thinner than its load wants, below 1 it is sound. |
| `lever_mm` | How far the load's centre sits from the throat. A load far out on a long arm wants more width. |
| `severed` | True when cutting the neck really parts the two sides, so `load_mm2` is the whole branch. False means the sides stay joined some other way, and the load is only the land standing above the throat: an undercount. |
| `lake_sides` | How many sides of the throat face a lake rather than the sea (0, 1 or 2). Widening such a neck means filling or shrinking the lake. |
| `point`, `throat`, `region` | Geometry in EPSG:3347: where it closes, a bar across the throat, and the narrow blob around it. |

The calibration comes from the bridge planner: 1 mm of causeway holds 400 mm² of
map (`bridges.mass_per_bridge_mm2`). So `needed_mm` is
`bridges.width_mm × √(load / 400 mm²)`, scaled up for a load far out on a lever.

`str(neck)` gives one line, for example
`0.20 mm holding 45 mm2 (wants 0.42 mm, severity 2.10), a lake on one side`.

**To fix a neck that is at risk**, widen it in the island editor, by drawing
land across it or bridging it, until its severity drops below 1. If it faces a
lake, that may mean filling part of the lake. Removing the land it holds up
also works, if that land does not matter.

---

## Library

```python
from lib.LIB_project_config import settings_files
from lib.LIB_stress_points import load_stress_params, stress_points, restress

params = load_stress_params(*settings_files())
report = stress_points(province, params)     # Polygon / MultiPolygon in EPSG:3347

print(report.verdict())                      # e.g. "1 of 3 necks at risk — worst …"
for neck in report.at_risk:
    print(neck)
```

- `report.necks` is worst first. `report.at_risk` is the ones at severity 1 or
  more, `report.worst` the highest severity, and `report.sound` is True when
  none is at risk.
- `report.measured` is False when the geometry could not be measured even after
  repair. **Not measured is not sound**: treat it as unknown. `report.repaired`
  says a self-intersecting ring was repaired first.
- Nothing is edited. This only measures.

**After an edit, call `restress`, not `stress_points` again.** It reuses the
raster the first call returned (`report.grid`) and recomputes only the tiles the
edit can reach, typically a fifth to a seventh of a full run:

```python
report = restress(report.grid, geom=edited_province, params=params)
print(report.rebuilt, report.tiles_recomputed, report.tiles_total)
```

Pass `geom` (the edited province) or `land` (a boolean grid of the same shape).
`dirty`, the cells that may have changed, defaults to working it out by
comparison, which is always correct; if you pass it yourself it must include
every changed cell. `report.rebuilt` is True when the grid could not be reused,
for example after a settings change or an edit outside the grid.
`StressParams(verify=True)` recomputes from scratch as well and checks the two
agree, for tests and for anyone who suspects a stale result.

For drawing, `severity_field(report)` and `width_field(report)` give grids for
the overlay, and `branch_mask(report, neck)` the land one neck holds up.

---

## Settings

All in printed millimetres, in the `stress` section of `project_config.json`,
plus two borrowed from elsewhere. The harness's **Save Settings** writes them to
`project_config.local.json`, and the island editor uses the same values.

| Setting | Default | What it does |
|---|---|---|
| `stress.pixel_mm` | 0.1 | The raster resolution. Nothing narrower than two pixels can be seen. |
| `stress.ceiling_mm` | 3.0 | Wider than this, a join is not a stress point. Also what keeps an edit cheap. |
| `stress.band_mm` | 0.025 | How finely throat widths are resolved. Coarser can merge two necks into one: at 0.05 British Columbia lost one. |
| `stress.min_lobe_mm2` | 25 | How much land must hang on each side before a join counts as a neck. |
| `stress.lever_power` | 1.0 | 0 weighs a load by its area alone; 1 also by how far out it sits. |
| `stress.report_above` | 0.0 | Necks below this severity are measured but not reported. |
| `stress.margin_mm` | 5.0 | Room around the land in the raster, so growing the coast a little does not force a rebuild. |
| `stress.tile_px` | 128 | The unit of reuse after an edit. Leave it: see below. |
| `bridges.mass_per_bridge_mm2` | 400 | The calibration: what 1 mm of bridge holds. |
| `print.border_thickness_mm` | 2.0 | The piece's thickness. |

---

## What to trust

- **Severity is a model, not a test print.** It is calibrated on one number the
  project already relies on (400 mm² per mm of bridge) and on in-plane bending.
  Treat 1.0 as "look at this", not as a guarantee either way.
- **A neck that is not `severed` has its load undercounted**, so its real
  severity is higher than reported. The island editor's status line counts them.
- **Only the 20 worst candidates are worked up into necks** (`WORST_KEPT`). They
  are ranked by load over throat width squared, so thin, heavily loaded necks
  come first, but on a large province some wide, sound necks are left out. Raising the cap reports more of them at no
  measurable cost; see
  [§14 of the plan](PLANNING_STRESS_POINTS.md#14-the-residue-was-in-the-pre-filter-and-the-ranking).
- **`tile_px` no longer changes the neck count** on the provinces measured, but
  every recorded severity was measured at 128, so it stays pinned there. One
  synthetic case, two equal necks around a lake, still picks a different one
  under one tile size.

---

## Cost

Measured at the defaults on the cleaned provinces, from the module docstring:

| Province | Grid | Full run | An edit |
|---|---|---|---|
| Nova Scotia | 0.5 Mpx | 0.36 s | 87 ms |
| Newfoundland and Labrador | 2.7 Mpx | 1.49 s | 229 ms |
| British Columbia | 3.3 Mpx | 1.74 s | 243 ms |
| Nunavut | 10.7 Mpx | 6.72 s | 979 ms |

Later accuracy fixes made both slower (Nunavut about 8.6 s for a full run and
2 s for an edit; see §12 and §13 of the plan). A full run belongs on a
background thread, as the editor and the harness do it.

---

## Tests

`tests/test_stress_points.py` covers the library on shapes where the answer is
known by construction: a dumbbell, a spit that holds nothing, two blobs joined
twice, lakes, and the tiling. `tests/test_stress_points_fort_rupert.py` pins a
real neck on the BC coast, and `tests/test_stress_points_ui.py` and
`tests/test_island_editor_stress.py` cover the two windows.
