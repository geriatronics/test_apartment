# Test Apartment

The apartment GARMI works in, as a simulation asset for NVIDIA Isaac Sim / Isaac Lab: rooms,
doors, furniture, a kitchen whose doors and drawers open, and a photoreal background
reconstructed from a scan of the real apartment.

> **Status: first working version, far from exact.** The rooms and their openings match a scan
> of the real apartment to a few centimetres; much of the furniture is stock models or boxes, and
> the kitchen's elements are off. What is accurate and what is not:
> [docs/discrepancies.md](docs/discrepancies.md). Help measuring: [survey](#measuring-the-apartment).

![The apartment model in Isaac Sim](docs/images/isaac_model.jpg)

## Viewing it

Needs an NVIDIA RTX GPU (driver 570 or newer), Docker with the NVIDIA Container Toolkit, and an X
display. From this directory:

```bash
docker compose up isaac         # with the photoreal background (Gaussian splat of the scan)
docker compose up isaac-model   # the apartment model alone
docker compose run --rm isaac-check   # headless: is the stage physically stable?
docker compose run --rm isaac-survey  # headless: render the survey's figures
```

The first start pulls Isaac Sim 6.1 (~32 GB). **Starting takes about four minutes:** the window
opens early with an empty scene and a black viewport, and the apartment loads only once Isaac Sim
is ready (the terminal prints `[apartment] opened ...`) — keep the window open until then. Running these accepts the [NVIDIA Isaac Sim licence](https://docs.isaacsim.omniverse.nvidia.com/latest/common/NVIDIA_Omniverse_License_Agreement.html).
Fly through the viewport: hold the right mouse button and use W A S D (Q/E down and up, the
scroll wheel sets the speed). For a video: *Window > Movie Capture*.

## Using it in your own scene

Reference or sublayer one of the entry stages (Z up, metres, kilograms):

| Stage | What it shows |
| --- | --- |
| [`usd/apartment.usda`](usd/apartment.usda) | the apartment model: rooms, furniture, kitchen; colliders, joints, a physics scene with gravity |
| [`usd/apartment_splat.usda`](usd/apartment_splat.usda) | the same model for collisions, hidden, behind the photoreal background — e.g. a robot and one table in front of the real apartment |

Movable furniture (dining table, side table, chair, floor lamp, nightstand, desk, bins) consists
of free rigid bodies; the room doors and the kitchen's 4 doors and 4 drawers are joints.

The background is the Gaussian-splat reconstruction of the scan of 2026-11-27 in daylight: it
shows that day's furniture (and GARMI, who stood in the living room) and covers mainly the
living room. It renders with Isaac Sim's RTX renderer (`omni.rtx.spg`, enabled by the compose
services).

## Contents

- [`usd/`](usd/): the stages above; `world.usda` and `Assets/` are the scene as delivered by
  Coohom, never edited; `furnishing.usda` is generated; `background/` holds the splat.
- [`layout/`](layout/): the real apartment over Coohom's design. `apartment.yaml` removes, moves
  and frees Coohom's furniture, adds what is missing as box placeholders, sets surface colours
  and colliders; `inventory.yaml` lists everything that permanently belongs to the apartment.
- [`survey/`](survey/): hand measurements, filled in piece by piece, and the printable survey.
- [`docs/discrepancies.md`](docs/discrepancies.md): what the model gets right and wrong, with the
  evidence.
- [`tools/`](tools/): `build_layer.py` writes `usd/furnishing.usda` from the layout;
  `survey_status.py` reports the survey's progress; `survey_sheet.py` builds the printable survey.
- [`isaac/`](isaac/): scripts for the Isaac Sim container — open a stage in the GUI, check
  physical stability, render views and fly-through videos.
- [`splat/`](splat/): how the background was made (structure-from-motion of the scan frames,
  NVIDIA 3DGRUT), for retraining it.

## Changing the furnishing

Edit [`layout/apartment.yaml`](layout/apartment.yaml) — move the dining table, add a placeholder,
change a colour — then rebuild the layer and check the stage still stands:

```bash
uv run tools/build_layer.py
docker compose run --rm isaac-check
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
