# Contributing

How to set up TerrainPrint for development, test a change, and get it merged.
For what the tools do, start with the [Usage Guide](docs/USAGE_GUIDE.md).

## Setup

TerrainPrint is developed on **Windows** with **Python 3.15**. CI runs the
tests on Windows and Ubuntu, and the suite passes in Docker too; see
[On Linux](docs/USAGE_GUIDE.md#on-linux) for the Linux setup. macOS has never
been tried.

```powershell
git clone https://github.com/DullemondWilliam/TerrainPrint.git
cd TerrainPrint
py -3.15 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`requirements.txt` pins the exact versions that CI tests. `pyproject.toml` gives
the looser ranges the code is known to need. If you change a dependency, change
both, and run the full test suite before you commit.

Most of the work needs no elevation model: the island editor, the borders and
the tests all run without it. To build terrain, get the DEM as described in
[Getting the elevation model](docs/USAGE_GUIDE.md#getting-the-elevation-model).

## Tests

Run the whole suite before you open a pull request:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

While you work, run only the files that cover what you changed. That is
quicker, and the suite takes a few minutes in full:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_border_split.py
```

- **Use pytest, not `unittest`.** The Qt UI tests need pytest-qt, and
  `unittest` skips them without saying so.
- The tests use the shipped settings in `project_config.json`, never this
  computer's `project_config.local.json`; see `tests/conftest.py`.
- No test reads `Data/` or needs the DEM. Real coastlines come from the `.wkt`
  fixtures in `tests/`, cut from the tracked province files, and rasters are
  built synthetically in `tmp_path`.
- To check a change on Linux from Windows, run the suite in Docker:
  `docker build -f docker/Dockerfile.test -t terrainprint-test .` then
  `docker run --rm terrainprint-test`.
- CI runs the full suite on Windows and Ubuntu, with `QT_QPA_PLATFORM=offscreen`,
  on every push to `main` and on every pull request
  ([.github/workflows/tests.yml](.github/workflows/tests.yml)).

## How the code is organized

The [Reference](docs/REFERENCE.md#directory-structure) lists every file. The
rules that hold it together:

- **Libraries never read the settings files.** Each library in `lib/` takes its
  settings as a structure (`ThinParams`, `BorderSettings` and so on) whose
  defaults are the shipped values, plus a `load_*` function that fills it from
  config files. Only the windows and the command-line tools call those.
  `tests/test_settings_api.py` fails if a library reads a file itself.
- **Every setting is in printed millimetres**, at one map scale. Geometry work
  is done in EPSG:3347; see [Coordinate Systems](docs/REFERENCE.md#coordinate-systems).
- **Windows follow the [UI Guide](docs/UI_GUIDE.md).** It gives each rule with
  the reason for it. `tests/test_terrain_editor_ui_guide.py` checks the terrain
  editor against it.
- **A new library gets a harness**: a small window in `harnesses/` for checking
  it on real geometry. See [Building UI Harnesses](docs/BUILDING_UI_HARNESSES.md).
- **A performance change needs a measurement.** Use the scripts in
  `benchmarks/`, and record the results as [Performance](docs/PERFORMANCE.md)
  does.

CI runs **ruff** on every push and pull request, and fails on unused imports
and variables, undefined names, redefinitions and syntax errors. Check before
you commit:

```powershell
.\.venv\Scripts\python.exe -m pip install ruff
.\.venv\Scripts\python.exe -m ruff check .
```

Formatting is not enforced. `pyproject.toml` has settings for black and isort
(100 columns), but the code does not follow them, and reformatting it all at
once would bury `git blame`.

## Commits and pull requests

- Make one commit for each significant change, and run the tests that cover it
  first.
- Write the subject as what the change does, in the imperative, for example
  "Add a printing and assembly guide". Use the body to say why.
- Work on a branch and open a pull request against `main`. CI must pass before
  it is merged.
- Update the docs in the same pull request as the code they describe, and add
  a line to [CHANGELOG.md](CHANGELOG.md) under **Unreleased**.
- Never commit the DEM, generated STLs, `project_config.local.json` or the
  screen calibration. `.gitignore` already excludes them.

## Data

Only `Data/JSon-Provinces-Orig/` is tracked: it is the pipeline's input. Do not
edit those files; the island editor saves its output to
`Data/JSonProvinces-Cleaned/`. The data is not under the code's MIT licence;
see [Data Sources](README.md#data-sources).
