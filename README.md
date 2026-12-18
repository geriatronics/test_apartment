# Test Apartment

The apartment GARMI works in, as a simulation asset: rooms, doors, furniture and a kitchen
whose doors and drawers open. It comes in two versions of the same apartment:

- **USD**, for NVIDIA Isaac Sim / Isaac Lab, with a photoreal background reconstructed from a
  scan of the real apartment. This is the source.
- **MuJoCo** (MJCF), generated from the USD version, for MuJoCo 4.1 or newer.

> **Status: first working version, far from exact.** The rooms and their openings match a scan
> of the real apartment to a few centimetres; much of the furniture is stock models or boxes, the
> kitchen is boxes built from the scans and photos. What is accurate and what is not:
> [docs/discrepancies.md](docs/discrepancies.md). Help measuring: [survey](#measuring-the-apartment).

![The apartment model in Isaac Sim](docs/images/isaac_model.jpg)
*In Isaac Sim*

![The apartment model in MuJoCo](docs/images/mujoco_model.jpg)
*In MuJoCo Studio*

## Viewing it in Isaac Sim

Needs an NVIDIA RTX GPU (driver 570 or newer), Docker with the NVIDIA Container Toolkit, and an X
display. From this directory:

```bash
docker compose up isaac         # with the photoreal background (Gaussian splat of a video)
docker compose up isaac-model   # the apartment model alone
docker compose run --rm isaac-check   # headless: is the stage physically stable?
docker compose run --rm isaac-survey  # headless: render the survey's figures
```

The first start pulls Isaac Sim 6.1 (~32 GB). **Starting takes about four minutes:** the window
opens early with an empty scene and a black viewport, and the apartment loads only once Isaac Sim
is ready (the terminal prints `[apartment] opened ...`) — keep the window open until then. Running these accepts the [NVIDIA Isaac Sim licence](https://docs.isaacsim.omniverse.nvidia.com/latest/common/NVIDIA_Omniverse_License_Agreement.html).
Fly through the viewport: hold the right mouse button and use W A S D (Q/E down and up, the
scroll wheel sets the speed). For a video: *Window > Movie Capture*.

## Viewing it in MuJoCo

With an NVIDIA GPU, Docker with the NVIDIA Container Toolkit and an X display:

```bash
docker compose up mujoco
```

This opens MuJoCo Studio. Double-click a door, a drawer or a piece of furniture to select it, then
hold Ctrl and drag with the right mouse button to pull it. Studio prints a `PanicLog` that its
`HandleAllocator arena is full` when it starts: harmless, the apartment has many parts.

Without Docker, [uv](https://docs.astral.sh/uv/) is enough for the headless tools:

```bash
uv run mujoco/physics_check.py   # is the model physically stable?
uv run mujoco/render_views.py    # render the rooms to .cache/mujoco_renders/
```

## Using it in your own scene

### USD

Reference or sublayer one of the entry stages (Z up, metres, kilograms):

| Stage | What it shows |
| --- | --- |
| [`usd/apartment.usda`](usd/apartment.usda) | the apartment model: rooms, furniture, kitchen; colliders, joints, a physics scene with gravity |
| [`usd/apartment_splat.usda`](usd/apartment_splat.usda) | the same model for collisions, hidden, behind the photoreal background — e.g. a robot and one table in front of the real apartment |

Movable furniture (dining table, side table, chair, floor lamp, nightstand, desk, bins) consists
of free rigid bodies; the room doors and the kitchen's 3 doors and 5 drawers are joints.

The background is the Gaussian-splat reconstruction of a walk-through video of 2026-12-16 in
daylight, with the table and the robot moved out: sharp in the living room, kitchen and dining
area and up to the roof, soft in the bedroom's outer corner and the bathroom. It renders with Isaac Sim's RTX renderer (`omni.rtx.spg`, enabled by the compose
services).

### MuJoCo

Include [`mujoco/apartment.xml`](mujoco/apartment.xml) in your model, or load
[`mujoco/scene.xml`](mujoco/scene.xml) to see the apartment alone. Metres, kilograms and Z up, in
the same coordinates as the USD version.

- Included in a model from another folder, it needs `<compiler meshdir="…/mujoco/assets"
  texturedir="…/mujoco/assets/textures"/>` after the include: MuJoCo looks for the assets beside
  the main file.
- What is seen is in geom group 2, what is touched in group 3.
- The lights are physical ones for MuJoCo's Filament renderer (Studio); the classic renderer
  needs a headlight or lights of your own, as `scene.xml` has.
- The room doors swing without friction, as in the USD version; the kitchen's doors and drawers
  are lightly damped.
- MuJoCo shows a face from its front only: open shells (a bin's walls, a leaf) are invisible
  from behind unless the layout lists them under `double_sided`.
- The photoreal background exists in the USD version only.

## Contents

- [`usd/`](usd/): the stages above; `world.usda` and `Assets/` are the scene as delivered by
  Coohom, never edited; `furnishing.usda` is generated; `background/` holds the splat.
- [`mujoco/`](mujoco/): the MuJoCo version. `apartment.xml` and `assets/` are generated, so edit
  the USD version or the layout instead; `scene.xml` adds the viewer's camera and display
  settings; `physics_check.py`, `render_views.py` and `viewer/` (the Studio container) go with it.
- [`layout/`](layout/): the real apartment over Coohom's design. `apartment.yaml` removes, moves
  and frees Coohom's furniture, adds what is missing as box placeholders, sets surface colours
  and colliders; `inventory.yaml` lists everything that permanently belongs to the apartment.
- [`survey/`](survey/): hand measurements, filled in piece by piece, and the printable survey.
- [`docs/discrepancies.md`](docs/discrepancies.md): what the model gets right and wrong, with the
  evidence.
- [`tools/`](tools/): `build_layer.py` writes `usd/furnishing.usda` from the layout;
  `usd_to_mjcf.py` writes the MuJoCo version from `usd/world.usda` and the layout; both build
  the placeholders and the kitchen from `layout_shapes.py`; `oak_staves.py` makes the worktop's
  texture;
  `survey_status.py` reports the survey's progress; `survey_sheet.py` builds the printable survey.
- [`isaac/`](isaac/): scripts for the Isaac Sim container — open a stage in the GUI, check
  physical stability, render views and fly-through videos.
- [`splat/`](splat/): how the background was made (structure-from-motion of the video stills,
  placed by the LiDAR scans, NVIDIA 3DGRUT), for retraining it.

## Changing the furnishing

Edit [`layout/apartment.yaml`](layout/apartment.yaml) — move the dining table, add a placeholder,
change a colour — then rebuild both versions and check that they still stand:

```bash
uv run tools/build_layer.py            # the USD version
uv run tools/usd_to_mjcf.py            # the MuJoCo version, takes a few minutes
docker compose run --rm isaac-check
uv run mujoco/physics_check.py
```

## Measuring the apartment

The model's dimensions come from a phone scan; a tape measure does better. **Print
[`survey/survey.pdf`](survey/survey.pdf)** and take it to the apartment: every measurement has a
rendering of the model with arrows on what to measure, the model's current value, and lines to
write on. Measure what you have time for — any single item helps.

Then enter the values in [`survey/measurements.yaml`](survey/measurements.yaml): open it on
GitHub, click the pencil, fill in `value`, `by` and `date`, and open a pull request.
`uv run tools/survey_status.py` lists what is still open; `uv run tools/survey_sheet.py` reprints
the PDF with the values entered so far (after changing a view in
[`survey/figures.yaml`](survey/figures.yaml), `docker compose run --rm isaac-survey` renders the
figures first).

## License

Apache License 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE).
