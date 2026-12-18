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

The run's place and overall shape are right; its elements are not. Scan values ±3–5 cm, x from
the model frame (east is +x):

| Element | Real (scan) | Model |
| --- | --- | --- |
| Drawer unit, 3 drawers | x −0.78 … −0.25 (≈ 0.53 m) | x −0.31 … 0.13 (0.45 m) ⚠️ 0.47 m too far east |
| Gap | ≈ 0.13 m | — |
| Dishwasher | x −0.12 … 0.38 (≈ 0.50 m) | ❌ not modelled; the model's empty bay is 0.25 m further east |
| Gap | ≈ 0.15 m | — |
| Sink unit, 2 doors | x 0.55 … 1.55 (≈ 1.00 m) | x 0.64 … 1.53 (0.89 m) ⚠️ |
| Tall cabinet | x 1.55 … 2.28, to the wall (≈ 0.73 m) | x 1.54 … 2.13 (0.60 m) ⚠️ |
| Worktop | x −0.78 … 1.55, top at 0.912 m | x −0.33 … 1.53, top at 0.945 m ⚠️ 3 cm high |
| Sink, handles, fronts | ⚠️ stock parts | photos |
| Doors and drawers | articulated (4 doors, 4 drawers), stable at rest | joint ranges and pull-out depths unchecked |

![Kitchen: scan points in front of the fronts, SfM points, plan view; model parts outlined](images/kitchen_vs_scan.png)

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
| Dishwasher | ❌ | see Kitchen |
| Radiators, ventilation duct | ❓ | seen in photos, not checked |

![Furniture in the scan (red) and in Coohom's original model (blue), floor plan](images/furniture_vs_scan.png)

The plan shows Coohom's original placement; `layout/apartment.yaml` has since moved, removed and
added furniture to match the scan.

## Look

- Colours come from the photos (hue from white-balanced patches, lightness judged per material,
  checked in renders from the photos' viewpoints) — approximate, no colour chart was in view.
- Lighting: the hall's lights are a grid of four disk lights 8 m up (height and brightness
  estimated); the environment is a neutral grey hall, not the real one.

## Physics

- Stable at rest: in 10 s of simulation no dynamic body moves more than 0.4 cm
  (`isaac/physics_check.py`).
- Movable furniture is free (rigid bodies with guessed masses); the room doors and the kitchen's
  doors and drawers are joints. Whether they open smoothly under a robot's push is untested.

## Photoreal background (Gaussian splat)

`usd/background/living_daylight.usdz` shows the apartment as scanned on 2026-11-27, in daylight:

- Garmi stood in the living room and is part of the splat (blurred where it moved), as are the
  dining table on the east wall and the other furniture of that day.
- Mainly the living room: most bedroom frames did not register; the bathroom is not covered.
- Baked light; the view through the windows is soft. Visual only — collisions come from the model.
