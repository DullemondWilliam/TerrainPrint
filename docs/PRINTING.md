# Printing and Assembly

How to print the STLs that the [terrain editor](USAGE_GUIDE.md#6-build-the-pieces-the-terrain-editor)
writes and put them together into one map.

This page separates three kinds of statement:

- **Printed with**: settings these pieces have actually been printed with.
- **Built into the geometry**: facts fixed by how the STLs are made. They hold
  whatever printer you use.
- **Not yet recorded**: things nobody has written down from a real print. Treat
  any advice about them as untested.

---

## 1. Printed with

| Setting | Value |
|---|---|
| Material | PLA |
| Nozzle | 0.4 mm |
| Layer height | 0.2 mm |

These match the project's shipped settings. `seam.nozzle_mm` and
`terrain.spacing_mm` are both 0.4 mm, and the pockets and base are whole
multiples of 0.2 mm (see below). If you print with a different nozzle, change
`seam.nozzle_mm` to match before building, as described in
[Settings](USAGE_GUIDE.md#7-settings).

---

## 2. Built into the geometry

### What you print

`Data/STL` holds two kinds of piece:

- `<province>.stl`: one terrain solid per province. Its underside is flat, with
  the connector pockets cut into it.
- `border_<province>_01.stl`, `_02` …: the border bar, in pieces that each fit
  the bed. The bottom layer of each piece carries the dovetail connectors that
  reach sideways into the provinces.

The `.frame.json` files beside the province STLs are for the tools, not the
slicer. Leave them where they are.

### Which way up

Both kinds of piece are built with a **flat bottom at z = 0**, so they load into
the slicer bottom-down, as they are. Neither needs supports:

- a province's pockets are open to the bed, so they print as holes in the first
  layers;
- the border bar's connectors are in its bottom layer, flat on the bed.

### Sizes, at the shipped settings

| What | Size | At 0.2 mm layers |
|---|---|---|
| Base plate under the terrain (`terrain.base_mm`) | 2.0 mm | 10 layers |
| Connector layer and pocket depth (`print.dovetail_mm`) | 1.0 mm | 5 layers |
| Border bar, minimum height (`print.border_thickness_mm`) | 2.0 mm | 10 layers |
| Connector fit clearance (`borders.clearance_mm`), per side | 0.2 mm | |
| Narrowest land kept by the island editor (`thin.width_mm`) | 1.0 mm | 2.5 nozzle widths |
| Bed size (`print.bed_mm`), with `print.bed_margin_mm` kept clear | 256 mm, 10 mm | |

The pocket depth is the connector **Height** plus **Height clear.** on the
Borders tab, and it must stay under **Base**. The terrain editor refuses to cut
pockets that would go through the base.

Relief is shallow: at 1:8,000,000 with the default ×10 exaggeration, Mount
Logan (5,959 m) stands 7.45 mm above sea level, so the tallest piece is under
10 mm including its base.

### Fit

The pieces only meet if they were built under the same map-wide settings:
scale, exaggeration, base, floor and spacing. Each province's `.frame.json`
records the settings it was built under. If you change one of them, rebuild
every piece. **Process All** builds them together in one run.

The **Assembly** view on the STL tab shows a solid laid into the border bar.
Check it before a long print: a pocket that missed its connector is visible
there.

### How it goes together

The map assembles **from the back**. Lay the province pieces face-down, then
drop the border bar pieces face-down into the corridor between them. Each
connector on the bar's bottom layer then drops into the pocket behind it, and
the dovetail shape keeps neighbouring provinces from sliding apart.

---

## 3. Not yet recorded

Nobody has yet written down any of the following from a real print. If you
print a map, add what you find here.

- **Fit of the connectors.** Whether 0.2 mm clearance per side is too tight or
  too loose in PLA, and how much elephant's foot on the first layer affects it,
  since the connectors and pockets sit on the bed.
- **Glue.** Whether the connectors hold the map on their own, or the pieces
  need gluing.
- **Assembly order.** Which pieces to place first, for example starting from
  one province and working outwards.
- **Printer and slicer.** Which ones were used, and any slicer settings beyond
  the three above, such as infill, walls and first-layer settings.
- **Print times and filament use** for a typical province and for the whole
  map.
