# Known discrepancies

How far the model is from the real apartment, element by element, and what each statement rests
on. Nothing here is tape-measured yet: the evidence is an iPhone LiDAR scan (Scaniverse,
2026-11-27, registered to the model with about 2 cm RMS on the walls), the 706 frames of that
scan (structure-from-motion, 1.9 cm RMS against the scan) and photos of 2026-12-01. The scan
smooths edges and fills small gaps, so its numbers hold to about ±3–5 cm; heights of horizontal
surfaces are better (±1–2 cm); they are measured by casting rays straight down onto both the scan and
the model. The hand survey in [`survey/measurements.yaml`](../survey/measurements.yaml)
replaces these numbers as it fills up.

The MuJoCo version is generated from the USD version, so everything below applies to both.

Legend: ✅ matches the scan · ⚠️ differs (by how much) · ❓ not checkable with what we have ·
📦 placeholder box at the scanned position · ❌ missing from the model

## Rooms and openings

| Element | Status | Evidence |
| --- | --- | --- |
| Living room and bedroom walls (floor plan) | ✅ within ~2 cm | scan registered to the walls |
| Bathroom walls | ❓ | not scanned |
| Wall height (3.00 m) | ❓ | the scan does not reach the wall tops reliably |
| Ceiling | — removed | the apartment stands in a hall and has none |
| Partition living/bedroom: 2 windows, bedroom door | ✅ within a few cm, heights included | elevation below |
| South wall: 3 windows, front door | ✅ within a few cm | elevation below |
| East wall: 5 windows to the observation room | ✅ 3 southern ones · ❓ 2 northern ones (behind the Kallax and the tall kitchen cabinet) | elevation below |
| West wall (bedroom): 3 windows | ✅ 2 · ❓ the northern one (behind the wardrobe) | elevation below |
| Outside window, living room | ✅ sill ~1.0 m, top ~2.8 m, side edges | elevation below |
| Outside window, bathroom | ❓ | not scanned |
| Bathroom door | ❓ | closed during the scan |
| Window frames, mullions, sills (shape) | ⚠️ stock window type | photos; layout of the mullions unchecked |
| Door leaves (shape, glass panels) | ⚠️ stock | photos |

![Wall elevations: scan points near each wall (dark), model windows (blue) and doors (red)](images/openings_vs_scan.png)

## Kitchen

Rebuilt from the evidence as boxes (`kitchen` in `layout/apartment.yaml`, shapes in
`tools/layout_shapes.py`): unit widths and the worktop from the scans, the look from the photos
and the scan video of 2026-12-16. x from the model frame (east is +x); scan values ±3–5 cm:

| Element | Model | Evidence |
| --- | --- | --- |
| Worktop | x −0.78 … 1.55, front edge y 7.15, top 0.91 m | both iPhone scans (top 0.905 / 0.909 m above the local floor) |
| Drawer unit, 3 drawers | x −0.78 … −0.25 | scan; drawer split and handles from photos |
| Gap · dishwasher · gap | 0.13 m · x −0.12 … 0.38 · 0.17 m | scan; the dishwasher is a static front |
| Sink unit, 1 door | x 0.55 … 1.05 | scan, photos |
| Right unit: pull-out and low drawer | x 1.05 … 1.55 | photos; pull-out or door ❓ |
| Tall cabinet, 2 doors | x 1.55 … 2.28; door split at 1.52 m; top 2.28 m ⚠️ | split from a photo with its camera solved from the run's corners; top 2.24–2.5 m by two methods; the lower front may be two fronts ❓ |
| Sink | 0.40 × 0.34 m bowl, square corners | scan; the real one has rounded corners and a wider rim |
| Fronts, handles, worktop | shaker fronts, black T-bars, oak butcher block | photo 163827 (daylight), renders compared from the photos' viewpoints |
| Doors and drawers | articulated (3 doors, 5 drawers), stable at rest | the tall doors open to 56° (lower, against the Kallax) and 87° (upper, the wall) |

Unit depths, drawer depths and the tall cabinet's height wait for the survey (`survey/`).

![Kitchen: scan points in front of the fronts, SfM points, plan view; the stock kitchen outlined](images/kitchen_vs_scan.png)

## Furniture

| Item | Status | Evidence / note |
| --- | --- | --- |
| Sofa | ✅ footprint, seat height (0.44 m) · ⚠️ back 13 cm high (0.875 vs 0.744 m), seat ~10 cm shallow | scan heights |
| Dining table | ⚠️ top 1.4 cm high (0.760 vs 0.746 m) · position from the scan | scan; Coohom's model, top size unchecked |
| Side table (black, star foot) | 📦 height guessed (0.70 m) | not captured by the scan; photos |
| Nightstand | ⚠️ 7 cm high (0.800 vs 0.729 m) · stock shape | scan heights |
| Chair | ⚠️ stock model, real chair differs; seat 3 cm low (0.455 vs 0.484 m) | photos, scan heights |
| Floor lamp | ⚠️ stock model of a similar lamp | photos |
| Care bed | 📦 footprint and mattress height (0.65 m) from the scan | real bed is height-adjustable |
| Wardrobe | 📦 footprint from the scans, height guessed | front face at x −4.555 in both iPhone scans (2026-11-27, 2026-12-16), within 2 cm |
| Kallax shelves (bedroom, living room) | 📦 exact 4 × 4 dimensions, no inserts | IKEA dimensions; positions from the scan |
| Standing desk | 📦 footprint and top height (0.75 m) from the scan | |
| Waste bins | 📦 | likely to leave the apartment |
| Toilet, basin, grab bars | ❓ stock, positions unchecked | bathroom not scanned |
| Overbed table (bathroom) | ❌ | photos |
| Dishwasher | 📦 static front | see Kitchen |
| Radiators, ventilation duct | ❓ | seen in photos, not checked |

![Furniture in the scan (red) and in Coohom's original model (blue), floor plan](images/furniture_vs_scan.png)

The plan shows Coohom's original placement; `layout/apartment.yaml` has since moved, removed and
added furniture to match the scan.

## Look

- Colours come from the photos (hue from white-balanced patches, lightness judged per material,
  checked in renders from the photos' viewpoints) — approximate, no colour chart was in view.
- The kitchen's surfaces (fronts, handles, steel, worktop) were matched against photo 163827 in
  renders from its solved camera; the worktop's oak staves are a texture made by
  `tools/oak_staves.py` from the model's own oak grain.
- Lighting: the hall's lights are a grid of four disk lights 8 m up (height and brightness
  estimated); the environment is a neutral grey hall, not the real one.

## Physics

- Stable at rest: in 10 s of simulation no dynamic body moves more than 0.4 cm
  (`isaac/physics_check.py`).
- Movable furniture is free (rigid bodies with guessed masses); the room doors and the kitchen's
  doors and drawers are joints. Whether they open smoothly under a robot's push is untested.

## Photoreal background (Gaussian splat)

`usd/background/apartment_daylight/` shows the apartment as filmed on 2026-12-16, in daylight,
with the table and the robot moved out:

- It shows that day's furniture; the model's movable furniture may stand elsewhere.
- Sharp in the living room, kitchen and dining area and on the roof. Soft in the bedroom's outer
  corner, which the camera saw only from a distance, and in the bathroom, filmed from the door.
- Placed in the model frame to 6.6 cm (median), 12–16 cm at the bedroom and bathroom ends: its
  walls can stand a few centimetres off the model's.
- Baked light. Visual only — collisions come from the model.
