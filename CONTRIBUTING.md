# Contributing to Peak Season

This guide shows how to add a new plant or seasonal moment (a "target") to Peak Season. Other
contributions are covered at the end.

## Set up

Requirements: [uv](https://docs.astral.sh/uv/) and Python 3.12 (pinned in `.python-version`;
uv installs it if needed). Node.js is only used to syntax-check `site/app.js`.

1. Fork `klee1611/peak-season` on GitHub and clone your fork.
2. Create a branch: `git checkout -b add-target-<id>`.
3. Install dependencies: `uv sync`.
4. Check that the tests pass before you change anything: `uv run pytest -q`.

## How targets work

Each target is one YAML file in `targets/` plus a photo prompt in `prompts/`. The ingest code,
the aggregation and the site are target-agnostic: they read stages, taxa and search phrases from
the YAML, so adding a plant needs no code changes. The model's reply is checked against the
stage ids in the YAML. A target stays hidden on the site until a maintainer sets
`validated: true` after its prompt passes validation.

## Add a new plant

### 1. Create the target file

Copy the closest existing target: `targets/maple.yaml` for foliage, `targets/sakura.yaml` for
flowers. Save it as `targets/<id>.yaml` and edit every field.

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Short lowercase id, for example `ginkgo`. Must be unique across `targets/`. |
| `display_name` | yes | English name shown in the UI, for example `Autumn leaves (maples)`. |
| `local_names` | no | Language code → name, for example `{ ja: 紅葉, ko: 단풍, zh-TW: 楓葉 }`. |
| `inat_taxa` | yes | List of `{ name, rank }` iNaturalist taxa. Must not be empty. |
| `stages` | yes | Ordered list of stages; the list index is the progress score. |
| `stages[].id` | yes | Stage id the model must reply with, for example `peak`. |
| `stages[].label` | yes | English label shown in the UI. |
| `stages[].local_labels` | no | Language code → label for the UI. |
| `stages[].go_now` | no | `true` for stages worth going out for. Default `false`. |
| `photo_prompt` | yes | Path to the photo prompt, for example `prompts/<id>_photo.txt`. |
| `text_prompt` | yes | Path to the text prompt, normally `prompts/generic_text.txt`. |
| `search_queries` | no | Language code → SerpApi query template with `{place}`. |
| `inat_annotation` | no | Phenology annotation: `term`, `in_season`, `validation_groups`. |
| `inat_annotation.term` | yes, if the block is set | iNaturalist controlled term label. |
| `inat_annotation.in_season` | yes, if the block is set | Values that mark the target as in season. |
| `inat_annotation.validation_groups` | no | Value → list of compatible stage ids. |
| `validated` | no | Default `false`. Only a maintainer sets it to `true`. |

The loader (`peakseason/targets.py`) rejects a target when:

- it has fewer than two stages, or two stages share an id;
- no stage has `go_now: true`;
- `inat_taxa` is empty;
- a `validation_groups` entry names a stage id that is not in `stages`;
- `photo_prompt` or `text_prompt` points to a file that does not exist;
- another file in `targets/` uses the same `id`.

A prompt whose first line is not `# version: N` fails when the model client loads it. The tests in
`tests/test_targets.py` also require that:

- every prompt file starts with `# version:`;
- a language labels either every stage or none (`test_stage_translations_are_complete`).

### 2. Choose the taxa

1. List taxa by name and rank, never by numeric ID. IDs are resolved at runtime.
2. Prefer specific taxa over a broad genus when the genus includes plants you do not want.
   For example, `sakura` lists ornamental cherries such as `Prunus serrulata` and
   `Prunus × yedoensis` instead of genus `Prunus`, which would include plums and wild cherries.
3. Write hybrid names with the multiplication sign `×`, as in `Prunus × yedoensis` (rank `hybrid`).
4. Check each name the way the code resolves it. The code calls `/v1/taxa?q=<name>&rank=<rank>`
   and takes the result whose `name` equals your name exactly:

   ```sh
   curl -s "https://api.inaturalist.org/v1/taxa?q=Ginkgo%20biloba&rank=species"
   ```

   Confirm that one result has exactly that `name` and `rank`, and `"is_active": true`.
5. Open `https://www.inaturalist.org/taxa/<id>` with the result's `id` to check by eye that it
   is the plant you mean.

A name that does not resolve is only logged as a warning and skipped at runtime, so the tests
will not catch it. Check every name.

### 3. Add the phenology annotation

`inat_annotation` is optional, but `peakseason.validate` cannot run without it.

1. List the controlled terms:

   ```sh
   curl -s https://api.inaturalist.org/v1/controlled_terms
   ```

   For plants, the useful terms are `Leaves` (values `Breaking Leaf Buds`, `Green Leaves`,
   `Colored Leaves`, `No Live Leaves`) and `Flowers and Fruits` (values `Flowers`,
   `Fruits or Seeds`, `Flower Buds`, `No Flowers or Fruits`).
2. Set `term` to one term label, copied exactly.
3. Set `in_season` to the values that mean the moment is happening. These are free signals: they
   mark the target as in season in a cell without a model call and move those photos to the front
   of the classification queue. They never set a stage.
4. Set `validation_groups` to map each annotation value to the stage ids it is compatible with.
   For maple, `Green Leaves: [green]` and `Colored Leaves: [turning, peak, past_peak]`.

### 4. Write the photo prompt

1. Copy `prompts/maple_photo.txt` or `prompts/sakura_photo.txt` to `prompts/<id>_photo.txt`.
2. Keep the first line `# version: 1`.
3. Keep the placeholders `$display_name` and `$stages`. The code fills them with the target's
   display name and a list of `- <stage id>: <label>` lines.
4. Rewrite the guidance for your plant: what counts as a photo of it, what to reject, and how to
   tell each stage apart.
5. Keep the reply format exactly as in the existing prompts:

   ```
   {"is_target_photo": true, "stage": "<stage id>", "progress": 0.0, "confidence": 0.0}
   ```

6. Set `text_prompt: prompts/generic_text.txt` unless your plant needs a different text prompt.

When you change a prompt later, increase its version number. The version is part of the
classification cache key, so an unchanged version keeps the old cached answers.

### 5. Add translations and search queries

1. Add `local_names` and `local_labels` for the UI languages `ja`, `ko` and `zh-TW`. English uses
   `display_name` and `label`. Label all stages in a language, or none.
2. Add `search_queries` for the spot languages in `data/spots.yaml`: `en`, `ja`, `ko`, `zh-TW`,
   `fr` and `de`. `{place}` is replaced by the spot's name in its language. A spot whose language
   has no template uses the `en` template.

### 6. Link famous spots (optional)

1. Add your target id to `known_for` of spots in `data/spots.yaml` that are known for it.
2. To add a new spot, use the fields of the existing entries: `name`, optional `local_name`,
   `lat`, `lng`, `country` (ISO 3166-1 alpha-2), `lang` (BCP-47) and `known_for`. Look up
   coordinates (for example in OpenStreetMap) instead of recalling them.

### 7. Leave the target unvalidated

Keep `validated: false` in your pull request. An unvalidated target is safe to merge: the
scheduled ingest skips it (no model time, no SerpApi searches) and the site hides it. It only
runs when named with `--target`, as in "Preview locally" below.

## Validate the prompt

Validation compares the model's stages with iNaturalist phenology annotations. It needs Ollama
running with the model (see "Run it locally" in `README.md`) and network access to iNaturalist.

1. Run:

   ```sh
   uv run python -m peakseason.validate --target <id>
   ```

   Optional flags: `--per-group N` (photos per annotation value, default 13) and
   `--until YYYY-MM-DD` (only photos observed on or before that date, for a held-out set).
2. Check the result. A pass needs at least 70% coarse-stage agreement on at least 20 photos.
3. Copy the printed Markdown into a new section in `NOTES.md`, as for maple and sakura.

You do not need a local model to contribute a target. If you ran validation, include the output
in your pull request. Setting `validated: true` is the maintainer's decision.

## Preview locally

1. Run a small ingest for your target and one bounding box (`minlng,minlat,maxlng,maxlat`):

   ```sh
   uv run python -m peakseason.ingest --target <id> --bbox "minlng,minlat,maxlng,maxlat" --max-photos 12
   ```

   This needs Ollama with the model, as above.
2. Serve the site: `uv run python -m http.server -d site 8000`.
3. Open `http://localhost:8000/?lat=<lat>&lng=<lng>&all=1`. The `all=1` parameter shows targets
   that are not validated yet.
4. Run `git status`. Ingest writes generated files to `site/` (`site/data/`, static pages,
   `sitemap.xml`) and `data/history/`. Do not commit those changes unless a maintainer asks;
   restore tracked files with `git restore site data/history` and delete any new untracked
   files that `git status` lists there.

## Run the CI checks

Run the same commands as `.github/workflows/ci.yml`:

```sh
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
node --check site/app.js
```

## Pull request checklist

- [ ] One plant per pull request.
- [ ] Files changed are normally `targets/<id>.yaml` and `prompts/<id>_photo.txt`, plus
      optionally `data/spots.yaml` and `NOTES.md`. No code changes.
- [ ] `validated: false`.
- [ ] All four CI commands pass.
- [ ] Each taxon name is listed in the description, with the `/v1/taxa` check that it resolves.
- [ ] No secrets, API keys or `.env` file.
- [ ] No generated changes under `site/` or `data/history/`.
- [ ] The description is in English and explains the plant, the stages and the taxa choices.

## Other contributions

For bugs, documentation fixes or other ideas, open an issue, or a pull request for small fixes.
Describe what you saw and what you expected, and include the commands you ran.
