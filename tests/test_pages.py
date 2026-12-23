import base64
import hashlib
import json
import re

import pytest

from peakseason import aggregate, export, pages
from peakseason.config import ROOT, Settings
from peakseason.spots import load_spots

from .conftest import NOW

ARASHIYAMA = (35.0090, 135.6745)
SITE_URL = "https://example.test"


@pytest.fixture
def site(tmp_path, targets, make_report):
    """A tiny exported site: Arashiyama at peak for maple, with a hostile attribution."""
    spots = load_spots(ROOT / "data" / "spots.yaml")
    reps = [
        make_report(
            stage="peak",
            lat=ARASHIYAMA[0],
            lng=ARASHIYAMA[1],
            attribution='(c) <script>alert(1)</script> "x"',
        ),
        make_report(stage="peak", lat=ARASHIYAMA[0], lng=ARASHIYAMA[1]),
    ]
    data_dir = tmp_path / "data"
    tl = list(targets.values())
    results = {tid: aggregate.aggregate(t, reps, NOW, 7, spots) for tid, t in targets.items()}
    export.export_targets(data_dir, tl)
    export.export_shards(data_dir, tl, results, NOW)
    (tmp_path / "index.html").write_text(
        (ROOT / "site" / "index.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    return Settings(
        _env_file=None,
        site_data_dir=data_dir,
        spots_path=ROOT / "data" / "spots.yaml",
        history_dir=tmp_path / "history",
        site_url=SITE_URL,
    )


def read(settings, rel):
    return (settings.site_data_dir.parent / rel).read_text(encoding="utf-8")


def test_spot_page_states_status_in_each_language(site):
    pages.write_pages(site)
    en = read(site, "spots/arashiyama/index.html")
    assert "Arashiyama: autumn leaves Peak as of" in en
    assert f'<link rel="canonical" href="{SITE_URL}/spots/arashiyama/">' in en
    ja = read(site, "ja/spots/arashiyama/index.html")
    assert "<h1>嵐山</h1>" in ja and "「見頃」" in ja
    assert '<html lang="ja">' in ja
    ko = read(site, "ko/spots/arashiyama/index.html")
    assert "&#x27;절정&#x27;" in ko and 'hreflang="zh-TW"' in ko
    # Directions search the spot by name, like the app.
    assert "destination=%E5%B5%90%E5%B1%B1%2C%20JP" in en


def test_untrusted_text_is_escaped(site):
    pages.write_pages(site)
    en = read(site, "spots/arashiyama/index.html")
    assert "<script>alert(1)" not in en
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in en


def test_language_homes_preset_their_language(site):
    pages.write_pages(site)
    root = read(site, "index.html")
    assert '<html lang="en">' in root  # the root follows the visitor's own preference
    assert read(site, "ja/index.html").count('<html lang="ja" data-lang="ja">') == 1
    ja_home = read(site, "ja/index.html")
    title = re.search(r"<title>(.*?)</title>", ja_home).group(1)
    assert "紅葉" in title and "桜" in title  # localized, and tolerates more plants
    assert root.count("<!-- seo:start -->") == 1


def test_regeneration_is_stable(site):
    assert pages.write_pages(site)
    assert pages.write_pages(site) == []


def test_sitemap_lists_every_language_version(site):
    pages.write_pages(site)
    xml = read(site, "sitemap.xml")
    assert f"<loc>{SITE_URL}/zh-tw/spots/arashiyama/</loc>" in xml
    assert 'hreflang="x-default"' in xml
    locs = re.findall(r"<loc>([^<]+)</loc>", xml)
    assert len(locs) == len(set(locs))


def test_history_keeps_one_entry_per_day(site):
    assert pages.record_history(site)
    assert not pages.record_history(site)
    [day] = json.loads((site.history_dir / f"{NOW.year}.json").read_text()).values()
    assert day["arashiyama"]["maple"] == {"stage": "peak", "reports": 2}


def test_spots_json_feeds_the_place_picker(site):
    pages.write_pages(site)
    spots = json.loads((site.site_data_dir / "spots.json").read_text(encoding="utf-8"))["spots"]
    arashiyama = next(s for s in spots if s["id"] == "arashiyama")
    assert arashiyama["local_name"] == "嵐山"
    assert (arashiyama["lat"], arashiyama["lng"]) == ARASHIYAMA


# Google Analytics 4 on every page.
GA_ID = "G-QYPE7PR1CN"
CONSENT_SRC = f'<script src="/consent.js" data-ga="{GA_ID}" defer></script>'
DENIED = (
    "gtag('consent', 'default', {analytics_storage: 'denied', ad_storage: 'denied', "
    "ad_user_data: 'denied', ad_personalization: 'denied'});"
)


def head_of(text):
    head, sep, _ = text.partition("</head>")
    assert sep, "page has no </head>"
    return head


def assert_tracked_once(text):
    assert text.count(GA_ID) == 2  # consent.js's data-ga and gtag('config', ...)
    assert text.count(CONSENT_SRC) == 1 and text.count(pages.GTAG) == 1
    # No page loads gtag.js itself: only /consent.js does, after the visitor clicks Allow.
    assert "googletagmanager.com/gtag/js" not in text
    assert pages.GTAG in head_of(text)


def test_generated_pages_carry_ga4_tag_in_every_language(site):
    pages.write_pages(site)
    for lang in pages.LANGS:
        for rel in ("spots/index.html", "spots/arashiyama/index.html"):
            assert_tracked_once(read(site, pages.folder(lang) + rel))


def test_language_homes_keep_the_template_ga4_tag(site):
    pages.write_pages(site)
    pages.write_pages(site)  # regenerating must not drop or duplicate it
    for lang in pages.LANGS:
        home = read(site, f"{pages.folder(lang)}index.html")
        assert_tracked_once(home)
        # The tag sits outside the block that regeneration rewrites.
        assert GA_ID not in pages.HOME_BLOCK.search(home).group(0)


def test_every_committed_html_page_has_ga4_tag_once():
    files = sorted((ROOT / "site").rglob("*.html"))
    assert len(files) > 100
    for f in files:
        assert_tracked_once(f.read_text(encoding="utf-8"))


def csp_directives():
    headers = (ROOT / "site" / "_headers").read_text(encoding="utf-8")
    csp = re.search(r"Content-Security-Policy: (.+)", headers).group(1)
    return {d.split()[0]: d.split()[1:] for d in csp.split(";") if d.strip()}


def test_csp_allows_ga4():
    csp = csp_directives()
    assert "https://www.googletagmanager.com" in csp["script-src"]
    assert "'unsafe-inline'" not in csp["script-src"]
    # The inline gtag() bootstrap is allowed by hash, so its text must match the CSP exactly.
    inline = re.search(r"<script>(.*?)</script>", pages.GTAG, re.DOTALL).group(1)
    digest = base64.b64encode(hashlib.sha256(inline.encode()).digest()).decode()
    assert f"'sha256-{digest}'" in csp["script-src"]
    for host in ("https://*.google-analytics.com", "https://*.analytics.google.com"):
        assert host in csp["connect-src"]
    assert "https://*.google-analytics.com" in csp["img-src"]


def test_ga4_consent_defaults_to_denied_before_config():
    assert DENIED in pages.GTAG
    assert pages.GTAG.index(DENIED) < pages.GTAG.index("gtag('config'")


def test_consent_script_loads_gtag_only_after_allow():
    js = (ROOT / "site" / "consent.js").read_text(encoding="utf-8")
    assert js.count("googletagmanager.com/gtag/js") == 1
    grant = js[js.index("function grant()") : js.index("function revoke()")]
    assert "googletagmanager.com/gtag/js" in grant  # the loader lives only in grant()
    assert 'analytics_storage: "granted"' in grant
    for lang in ("en", "ja", "ko", "zh-TW"):  # one string set per site language
        assert f"{lang}: {{" in js or f'"{lang}": {{' in js
