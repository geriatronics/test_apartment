# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed
- **A sharper photoreal background, up to the roof** — the Gaussian splat is retrained from a
  walk-through video of 2026-12-16 (4K, ultra-wide, the table and the robot moved out): 1,602
  stills instead of 539 frames, 27.9 dB on its test views instead of 22.8, with the roof, the
  kitchen and most of the bedroom now in it and no robot in the living room. The stills are
  placed in the model frame by the RGB frames of the same day's LiDAR scans and white-balanced
  from the walls; the splat ships as four partitions under GitHub's file limit.
  `usd/background/apartment_daylight/` replaces `living_daylight.usdz`; `splat/` holds the new
  pipeline.
- **The kitchen, rebuilt from the scans and photos** — Coohom's stock kitchen gave way to a run
  of boxes with the real units: drawer unit, dishwasher between two open gaps, sink unit, a
  pull-out with a low drawer and the tall cabinet, at the widths both iPhone scans show, under an
  oak worktop at 0.91 m with an inset sink. Shaker fronts, black T-bar handles where the photos
  have them, and the surfaces' colour, gloss and metal matched to a photo in renders from its own
  camera; the worktop's staves are a texture made by `tools/oak_staves.py`. Its 5 drawers and 3
  doors move on joints in both versions, lightly damped. `tools/layout_shapes.py` builds the
  placeholders for both tools, so the versions cannot drift apart; the layout gains `finishes`,
  `z`, a `lift` for moved actors and `double_sided`.
- **The survey follows the new kitchen** — its kitchen pages show the rebuilt run, with arrows on
  its units and the model's values in `survey/measurements.yaml`; the tall cabinet's page asks
  whether its lower front is one piece, the sink unit's whether the east unit pulls out.

### Fixed
- **The sofa's middle seat cushion shows in MuJoCo** — Coohom's mirrored half of the sofa is
  inside out, and touching cushions were judged as one part, so the converter left one inside
  out; parts are now told apart by shared edges.
- **The bin is seen from inside in MuJoCo** — MuJoCo draws a face from its front only; the
  layout's `double_sided` gives an open shell's faces a back (only the bin's, 0.6 % more
  triangles, not every open part's 29 %).
- **Wardrobe 14 cm further west** — its front now stands where both iPhone scans put it
  (x −4.555); it stood 14 cm into the bedroom.

### Added
- **The apartment for MuJoCo** — `mujoco/apartment.xml`, generated from the USD scene and
  `layout/apartment.yaml` by `tools/usd_to_mjcf.py`, with no edits by hand: the same rooms,
  furniture, doors and drawers, colliders that follow each object's shape, and the hall's lights
  for MuJoCo 4.1's Filament renderer. `docker compose up mujoco` opens it in MuJoCo Studio;
  `mujoco/physics_check.py` and `mujoco/render_views.py` check and render it headless. The
  tools and the viewer run on MuJoCo 4.2; the model also loads in 4.1.
- **A printable survey** — `survey/survey.pdf`: every measurement with renderings of the model,
  dimension arrows placed on the model's surfaces (opening vs frame, top edge vs floor), the
  model's value and a line to write on per arrow; built by `tools/survey_sheet.py` from
  `survey/figures.yaml` and renders made with `docker compose run --rm isaac-survey`. A view can
  hide furniture in the way or open a door or pull out a drawer for that render only, so the doors'
  clear openings and leaves and a drawer's inside are shown as they are measured. Values entered
  in the YAML file print filled in.
- **The apartment for Isaac Sim** — `usd/apartment.usda`: Coohom's delivered scene
  (`usd/world.usda`, untouched) under a furnishing layer generated from `layout/apartment.yaml`
  by `tools/build_layer.py`. The layer brings the model to the real apartment as scanned:
  furniture removed, moved and freed as rigid bodies, the missing pieces (care bed, wardrobe, two
  Kallax shelves, standing desk, side table, bins) as box placeholders with colliders, surface
  colours from photos, a sofa collider that does not fill its corner; and to the hall it stands
  in: no ceiling, the hall's lights above, a neutral environment. Physically stable at rest, with
  a floor collider, gravity and metric units.
- **A photoreal background** — `usd/apartment_splat.usda` shows a Gaussian-splat reconstruction
  of the scan's frames (USD ParticleField, 750k Gaussians, colour in half precision) in the model frame, with the
  model kept for collisions; `splat/` documents how it was made (COLMAP, NVIDIA 3DGRUT).
- **Isaac Sim launchers** — `docker compose up isaac` / `isaac-model` open the stages in the GUI;
  `docker compose run --rm isaac-check` simulates the stage at rest and reports what moves;
  `isaac/` also renders views and fly-through videos headless.
- **Inventory, discrepancies, survey** — `layout/inventory.yaml` lists what permanently belongs
  to the apartment and how it is modelled; `docs/discrepancies.md` what the model gets right and
  wrong, with the evidence; `survey/measurements.yaml` what to measure by hand, to be filled in
  piece by piece (`tools/survey_status.py` shows progress).

### Fixed
- **Heights in the discrepancy list** — surfaces are now measured by casting rays straight down
  onto scan and model; the earlier histogram also counted undersides. The worktop is 3 cm too
  high (not 2 cm too low), the sofa's seat matches (not 17 cm too low) while its back is 13 cm too
  high, the dining table is 1.4 cm and the nightstand 7 cm too high; the care bed's mattress
  placeholder is raised to the scanned 0.65 m.
- **Headless renders came back empty** when the Isaac Sim container ran as root;
  `isaac/run_headless.sh` runs the headless services as the image's own user.
