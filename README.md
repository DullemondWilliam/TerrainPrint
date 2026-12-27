# TerrainPrint

Turn Canadian province boundaries (GeoJSON) and a national elevation model
(GeoTIFF) into STL files that print and fit together as a physical relief map.

The map prints as separate pieces:

- **one terrain solid per province**, with the real elevation on top, cut to the
  coastline;
- **a border bar** that runs along every border between provinces. Dovetail
  connectors on its underside drop into pockets cut into the bottom of the
  province pieces, which holds the map together.

Everything is built at one map scale (1:8,000,000 by default) and every setting
is given in printed millimetres.

![The terrain editor's Borders tab: the border corridor and its connectors carved between New Brunswick, Nova Scotia and Prince Edward Island.](docs/images/terrain_editor_borders.png)

## Quick Start

You need Python 3.15. TerrainPrint is developed on Windows, so the commands
below are for PowerShell. The test suite also passes on Linux, and the
[Usage Guide](docs/USAGE_GUIDE.md#on-linux) has the Linux commands. macOS has
never been tried.

**1. Install**

```powershell
git clone https://github.com/DullemondWilliam/TerrainPrint.git
cd TerrainPrint
py -3.15 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**2. Add the elevation model.** The DEM is not in the repository (about 7 GB).
It is NRCan's [MRDEM](https://open.canada.ca/data/en/dataset/18752265-bda3-498c-a4ba-9dfe68cb98da)
terrain model, downsampled from 30 m to 120 m; the
[Usage Guide](docs/USAGE_GUIDE.md#getting-the-elevation-model) gives the QGIS
steps and the one `gdalwarp` command that make it. Put it at
`Data/Canada120m-Orig/Canada120m.tif`, or a copy already reprojected to
EPSG:3347 at `Data/Canada120m-3347/Canada120m_3347.tif`. The province files
are included, so the island editor works without it.

**3. Run the two editors, in this order**

```powershell
.\.venv\Scripts\python.exe UI_island_editor.py     # clean up a province
.\.venv\Scripts\python.exe UI_terrain_editor.py    # build its STLs
```

The STLs land in `Data/STL`. The **[Usage Guide](docs/USAGE_GUIDE.md)** walks
through the whole workflow step by step, and
**[Printing and Assembly](docs/PRINTING.md)** covers printing the pieces and
putting the map together.

## Tools

| Tool | What it is for |
|---|---|
| `UI_terrainprint.py` | The whole pipeline in one window. Start from a list of your projects, and keep each map's work in its own folder: choose the province, surrounding and GeoTIFF inputs, clean each province in the island editor, and see what changed against the original. |
| `UI_island_editor.py` | Clean up one province so it can be printed: remove small islands, cut land too thin to print, merge and bridge islands, erase, remove lakes. A side panel marks thin land and necks at risk of breaking. |
| `UI_terrain_editor.py` | The terrain pipeline in three tabs: **Import** the DEM and regions, define the **Borders**, and build the **STL**s, one province at a time or all at once with **Process All**. |
| `ScreenRuler.py` | Optional. Measure your monitor's real pixel size, so the island editor's **Real Size** shows a province at its printed size. |
| `harnesses/` | Developer tools: one small window per library. See [BUILDING_UI_HARNESSES.md](docs/BUILDING_UI_HARNESSES.md). |

## How It Works

```mermaid
flowchart TD
    subgraph inputs["Inputs"]
        GJ["Province GeoJSON<br/>Data/JSon-Provinces-Orig<br/>EPSG:4326"]
        TIF["National DEM<br/>Canada120m.tif<br/>EPSG:3979"]
    end

    subgraph island["UI_island_editor.py — once per province"]
        IE["Remove small islands, amputate thin land,<br/>merge / bridge islands, remove lakes;<br/>check printability and stress"]
    end
    GJ --> IE --> CLEAN["Cleaned provinces<br/>Data/JSonProvinces-Cleaned"]

    subgraph terrain["UI_terrain_editor.py"]
        IMP["1 · Import<br/>DEM, provinces to print,<br/>surrounding regions"]
        BOR["2 · Borders<br/>simplify in one topology, carve the corridor,<br/>place connectors, plan splits"]
        STL["3 · STL<br/>warp + crop the DEM to EPSG:3347,<br/>mesh, cut the coastline, pocket"]
        BAR["Border bar<br/>draped over the DEM,<br/>in bed-sized pieces"]
    end
    CLEAN --> IMP
    TIF --> IMP
    IMP --> BOR --> STL
    BOR --> BAR

    STL --> OUT["Data/STL<br/>one solid per province + .frame.json<br/>border bar pieces"]
    BAR --> OUT

    classDef data fill:#e3f2fd,stroke:#1565c0,color:#0d47a1;
    classDef out fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20;
    class GJ,TIF,CLEAN data;
    class OUT out;
```

Building terrain in QGIS with the DEMto3D plugin is still possible as an
alternative; see [USING_DEMTO3D.md](docs/USING_DEMTO3D.md).

## Documentation

Every document is listed, by what it is for, in the
**[documentation index](docs/README.md)**. The two to start with:

- [Usage Guide](docs/USAGE_GUIDE.md): province files to printable STLs, step by
  step, including [Troubleshooting](docs/USAGE_GUIDE.md#8-troubleshooting). The
  most common problem is `ModuleNotFoundError`, which means the requirements
  are not installed in the venv you are running.
- [Printing and Assembly](docs/PRINTING.md): slicer settings, which way up,
  sizes and fit, and how the pieces go together.
- [Reference](docs/REFERENCE.md): directory structure, settings, file formats,
  coordinate systems and command-line tools.

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Use pytest, not `unittest`: the Qt UI tests need pytest-qt and `unittest`
silently skips them. The tests use the shipped settings rather than whatever
this computer has saved; see `tests/conftest.py`.

For measured performance changes, reproducible benchmarks and deferred
findings, see [Performance](docs/PERFORMANCE.md).

## Data Sources

- Province boundaries: [SimpleMaps](https://simplemaps.com)
- Elevation: [Medium Resolution Digital Elevation Model (MRDEM)](https://open.canada.ca/data/en/dataset/18752265-bda3-498c-a4ba-9dfe68cb98da),
  Natural Resources Canada, under the
  [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada)
- Natural Earth data: [Natural Earth](https://www.naturalearthdata.com)

## License

The code is under the [MIT License](LICENSE). That license does not cover the
files in `Data/`: they remain under their providers' terms.
