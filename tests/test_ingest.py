"""End-to-end ingest on recorded fixtures with a fake model: no network, no Ollama."""

import json
from datetime import UTC, datetime

import httpx

from peakseason.config import ROOT, Settings
from peakseason.ingest.__main__ import run
from peakseason.store import Store

NOW = datetime(2026, 10, 9, 23, 0, tzinfo=UTC)


class FakeModel:
    name = "fake"

    def __init__(self):
        self.photo_calls = 0

    async def complete(self, prompt, image=None):
        if image is not None:
            self.photo_calls += 1
            stage = "full_bloom" if "blossom" in prompt.lower() else "peak"
            return json.dumps({"is_target_photo": True, "stage": stage, "confidence": 0.9})
        return '{"place": null, "stage": null, "confidence": 0.2}'


def settings(tmp_path, **kw):
    return Settings(
        _env_file=None,
        sqlite_path=tmp_path / "db.sqlite",
        site_data_dir=tmp_path / "out",
        history_dir=tmp_path / "history",  # never the tracked data/history/
        spots_path=ROOT / "data" / "spots.yaml",
        **kw,
    )


async def run_once(tmp_path, model, **kw):
    from .conftest import fake_inat_handler

    return await run(
        settings(tmp_path, **kw),
        now=NOW,
        model=model,
        http_transport=httpx.MockTransport(fake_inat_handler),
    )


async def test_full_run_exports_three_countries(tmp_path):
    model = FakeModel()
    assert await run_once(tmp_path, model, max_photos_per_run=200) == 0
    out = tmp_path / "out"
    index = json.loads((out / "index.json").read_text())
    shards = set(index["shards"])
    assert {"dp", "xn", "wy"} <= shards  # Toronto, Kyoto, Seoul
    assert all("maple" in index["shards"][s]["in_season"] for s in ("dp", "xn", "wy"))

    targets = json.loads((out / "targets.json").read_text())
    assert {"maple", "sakura"} <= {t["id"] for t in targets["targets"]}

    stats = json.loads((out / "run_stats.json").read_text())
    assert stats["serpapi"]["skipped"] == "no key"
    assert stats["classification"]["classified_this_run"] == model.photo_calls

    for shard in shards:
        data = json.loads((out / "shards" / f"{shard}.json").read_text())
        for cells in data["targets"].values():
            for c in cells:
                assert c["stage"] in {"green", "turning", "peak", "past_peak",
                                      "buds", "first_bloom", "full_bloom", "falling_petals",
                                      "not_enough_reports"}  # fmt: skip
                for e in c["evidence"]:
                    assert e["license"] and e["attribution"] and e["link"]


async def test_second_run_uses_cache_and_changes_nothing(tmp_path):
    first = FakeModel()
    await run_once(tmp_path, first, max_photos_per_run=200)
    second = FakeModel()
    await run_once(tmp_path, second, max_photos_per_run=200)
    assert first.photo_calls > 0 and second.photo_calls == 0
    stats = json.loads((tmp_path / "out" / "run_stats.json").read_text())
    assert stats["files_changed"] == []


async def test_budget_caps_model_calls(tmp_path):
    model = FakeModel()
    await run_once(tmp_path, model, max_photos_per_run=4)
    assert model.photo_calls == 4
    cached = Store(tmp_path / "db.sqlite").db.execute("SELECT COUNT(*) FROM classifications")
    assert cached.fetchone()[0] == 4


async def test_filtered_run_keeps_data_outside_its_scope(tmp_path):
    from .conftest import fake_inat_handler

    s = settings(tmp_path, max_photos_per_run=200)
    transport = httpx.MockTransport(fake_inat_handler)
    await run(s, now=NOW, model=FakeModel(), http_transport=transport)
    before = json.loads((tmp_path / "out" / "index.json").read_text())

    # Dev run: maple only, Toronto bbox only.
    toronto = (-79.6, 43.55, -79.2, 43.85)
    await run(s, "maple", toronto, now=NOW, model=FakeModel(), http_transport=transport)
    after = json.loads((tmp_path / "out" / "index.json").read_text())
    assert after["shards"] == before["shards"]  # Kyoto/Seoul maples and sakura are kept

    targets = json.loads((tmp_path / "out" / "targets.json").read_text())
    assert {"maple", "sakura"} <= {t["id"] for t in targets["targets"]}


async def test_serpapi_key_reserves_time_for_snippets(tmp_path):
    # The whole deadline is reserved for text, so no photo may be classified.
    model = FakeModel()
    await run_once(
        tmp_path,
        model,
        serpapi_api_key="test",
        classify_deadline_min=20,
        text_reserve_min=20,
    )
    assert model.photo_calls == 0


async def test_unvalidated_target_costs_nothing_in_a_full_run(tmp_path):
    """A merged but unvalidated target is hidden on the site, so production must skip it."""
    from .conftest import fake_inat_handler

    targets_dir = tmp_path / "targets"
    targets_dir.mkdir()
    (tmp_path / "prompts").symlink_to(ROOT / "prompts")  # prompt paths are relative to the root
    for f in (ROOT / "targets").glob("*.yaml"):
        (targets_dir / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    draft = (ROOT / "targets" / "maple.yaml").read_text(encoding="utf-8")
    draft = draft.replace("id: maple", "id: draft", 1)
    draft = draft.replace("validated: true", "validated: false")
    (targets_dir / "draft.yaml").write_text(draft, encoding="utf-8")

    s = settings(tmp_path, targets_dir=targets_dir, max_photos_per_run=200)
    transport = httpx.MockTransport(fake_inat_handler)
    full, preview = FakeModel(), FakeModel()

    await run(s, now=NOW, model=full, http_transport=transport)
    stats = json.loads((tmp_path / "out" / "run_stats.json").read_text())
    assert "draft" not in stats["targets"]
    assert {"maple", "sakura"} <= set(stats["targets"])

    # Naming it explicitly (the contributor's local preview) still runs it.
    await run(s, "draft", now=NOW, model=preview, http_transport=transport)
    stats = json.loads((tmp_path / "out" / "run_stats.json").read_text())
    assert set(stats["targets"]) == {"draft"}
    assert preview.photo_calls > 0


async def test_demoted_target_cells_are_dropped_by_the_next_full_run(tmp_path):
    from .conftest import fake_inat_handler

    targets_dir = tmp_path / "targets"
    targets_dir.mkdir()
    (tmp_path / "prompts").symlink_to(ROOT / "prompts")
    for f in (ROOT / "targets").glob("*.yaml"):
        (targets_dir / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    # A second validated target on the same taxa, so the fixtures give it cells too.
    maple = (ROOT / "targets" / "maple.yaml").read_text(encoding="utf-8")
    draft = targets_dir / "draft.yaml"
    draft.write_text(maple.replace("id: maple", "id: draft", 1), encoding="utf-8")
    s = settings(tmp_path, targets_dir=targets_dir, max_photos_per_run=200)
    transport = httpx.MockTransport(fake_inat_handler)

    def targets_with_cells():
        shards = (tmp_path / "out" / "shards").glob("*.json")
        return {t for f in shards for t, c in json.loads(f.read_text())["targets"].items() if c}

    await run(s, now=NOW, model=FakeModel(), http_transport=transport)
    assert {"maple", "draft"} <= targets_with_cells()

    # Demote it: the next full run skips it and must drop its cells, not carry them forward.
    text = draft.read_text(encoding="utf-8").replace("validated: true", "validated: false")
    draft.write_text(text, encoding="utf-8")
    await run(s, now=NOW, model=FakeModel(), http_transport=transport)
    assert "draft" not in targets_with_cells()
    assert "maple" in targets_with_cells()
    index = json.loads((tmp_path / "out" / "index.json").read_text())
    assert not any("draft" in sh["in_season"] + sh["go_now"] for sh in index["shards"].values())


def test_ingest_tests_never_touch_tracked_history(tmp_path):
    assert settings(tmp_path).history_dir == tmp_path / "history"


async def test_validated_target_keeps_cells_when_its_taxa_fail_to_resolve(tmp_path):
    """One bad /v1/taxa lookup must not wipe a live plant from the site."""
    from .conftest import fake_inat_handler

    targets_dir = tmp_path / "targets"
    targets_dir.mkdir()
    (tmp_path / "prompts").symlink_to(ROOT / "prompts")
    for f in (ROOT / "targets").glob("*.yaml"):
        (targets_dir / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    maple = (ROOT / "targets" / "maple.yaml").read_text(encoding="utf-8")
    draft = targets_dir / "draft.yaml"
    draft.write_text(maple.replace("id: maple", "id: draft", 1), encoding="utf-8")
    s = settings(tmp_path, targets_dir=targets_dir, max_photos_per_run=200)
    transport = httpx.MockTransport(fake_inat_handler)

    def cells_of(target_id):
        shards = (tmp_path / "out" / "shards").glob("*.json")
        return [c for f in shards for c in json.loads(f.read_text())["targets"].get(target_id, [])]

    await run(s, now=NOW, model=FakeModel(), http_transport=transport)
    before = cells_of("draft")
    assert before

    # Still validated, but its taxon no longer resolves: the run skips it for now.
    draft.write_text(
        draft.read_text(encoding="utf-8").replace("name: Acer", "name: Nonexistus"),
        encoding="utf-8",
    )
    await run(s, now=NOW, model=FakeModel(), http_transport=transport)
    assert cells_of("draft") == before
    assert cells_of("maple")
