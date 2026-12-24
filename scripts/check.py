# SPDX-License-Identifier: Apache-2.0
# Code authors: Vijay and Codex
"""Check generated pages, local links, guide titles and the text indexes."""
from html.parser import HTMLParser
import argparse
import hashlib
import html
import json
from pathlib import Path
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET
from build import STATIC_ROOT_FILES
from outsider import Blocks
from guide_flow import check_guide_flow
from guide_prose import check as check_guide_prose

ROOT = Path(__file__).resolve().parents[1]
PROSE_GUIDES = {page["slug"] for page in json.loads((ROOT / "pages.json").read_text())
                if page["slug"] != "index" and not page.get("kind")}
GUIDE_CONTEXT = {
    "agent-spend": "Recorded spend is source accounting, not an invoice. Missing and ambiguous identities stay in the totals; attribution does not establish why usage changed.",
    "langfuse-spend": "Costs and GENERATION counts are Langfuse records, not an invoice or independently verified provider requests. Manifests verify the local copy, not upstream ingestion completeness.",
    "cardinality": "diagnose reads your collector configuration; your metrics backend reports live series counts.",
    "token-spike": "A flag marks a session worth a look. With real data, the report shows ranges wherever bounds differ.",
    "tokenmaxxing": "Reported tokens measure usage, not productivity or useful work. Rankings from keyed IDs are pseudonymous: whoever holds the key can identify people.",
    "litellm-spend": "these are the tokens and spend LiteLLM recorded, not your provider invoice. A change between periods shows what moved, not why.",
    "row-coverage": ["The daily totals are LiteLLM's second record of the same traffic, not an independent count. A request missing from both records can't be seen.",
                     "Export completed days only, so both records have finished writing."],
    "routing": ["The model shown is the one the gateway recorded, not a confirmation from the provider.",
                "A change in the model mix shows what changed, not why.",
                "Requests with an unknown model stay in the totals.",
                "Only rows LiteLLM marks as classifier calls count as classifier cost."],
    "what-if": "This synthetic example checks repricing arithmetic for recorded model attempts with complete token splits, not completed-task costs.",
    "session-budget": "Recorded session totals are review evidence, not an enforcement verdict or completed-task costs. Missing identities stay unattributed; absent recorded rejections do not prove that no rejection occurred.",
    "cache-check": "Uncached-input growth can reflect input volume or workload mix, not necessarily a per-key cache-share loss. These recorded shares do not diagnose causes or costs; the synthetic example checks arithmetic, not provider cache behavior. Summary-based investigate reports support aggregate shares with sufficient coverage, but do not show per-model cache breakdowns or cache-weighted key/session rankings.",
    "anomalies": "This example checks planted changes. Review any flag against your own history; sessions that turn over often can look newly prominent.",
    "traces-usage": "Readiness describes fields in the captured model attempts; zeros without declared usage origin remain unknown.",
    "distinct-users": "Distinct counts are statistical estimates. Your application hashes raw IDs before they reach the sketch.",
}
GUIDE_PATHS = {
    "agent-spend": ["#run", "#source", "#sample"],
    "langfuse-spend": ["#run", "#access", "#sample"],
    "litellm-spend": ["#run", "#access", "#file", "#sample"],
    "row-coverage": ["#run", "#access", "#file", "#sample"],
    "routing": ["#run", "#scope", "litellm-spend.html#access", "#file", "#sample"],
    "session-budget": ["#run", "litellm-spend.html#access", "#file", "#sample"],
    "cache-check": ["#run", "litellm-spend.html#access", "#file", "#sample"],
    "what-if": ["#run", "litellm-spend.html#access", "#file", "#workload", "#sample"],
    "token-spike": ["#run", "#setup", "#file", "#sample"],
    "tokenmaxxing": ["#run", "#setup", "#file", "#sample"],
    "cardinality": ["#run", "#configure", "#sample"],
    "anomalies": ["#run", "#setup", "#sample"],
    "traces-usage": ["#run", "#capture", "#sample"],
    "distinct-users": ["#run", "#sample"],
}


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.h1 = 0
        self.commands = 0
        self.has_description = False
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        self.h1 += tag == "h1"
        self.commands += tag == "pre" and "data-run" in attrs
        if tag in {"a", "link", "img"}:
            self.links.append(attrs.get("href", attrs.get("src", "")))
        if tag == "meta" and attrs.get("name") == "description":
            self.has_description = bool(attrs.get("content"))


class ReadingFlow(HTMLParser):
    """Track block order while treating links and emphasis as inline text."""
    def __init__(self, study=False):
        super().__init__()
        self.blocks = []
        self.text_block = None
        self.study = study

    def handle_starttag(self, tag, attrs):
        if self.study and tag == "div" and "equation" in dict(attrs).get("class", "").split():
            tag = "equation"
        blocks = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "pre", "ul", "ol"}
        if tag in blocks or self.study and tag in {"table", "equation"}:
            self.blocks.append([tag, ""])
            self.text_block = self.blocks[-1] if tag == "p" or tag.startswith("h") else None

    def handle_endtag(self, tag):
        if self.text_block is not None and tag == self.text_block[0]:
            self.text_block = None

    def handle_data(self, data):
        if self.text_block is not None:
            self.text_block[1] += data


def check_reading_flow(source, *, study=False):
    flow = ReadingFlow(study=study)
    flow.feed(source)
    for index, (tag, text) in enumerate(flow.blocks):
        following = flow.blocks[index + 1][0] if index + 1 < len(flow.blocks) else None
        if tag.startswith("h") and following and following.startswith("h"):
            raise AssertionError(f"heading followed directly by a heading: {text.strip()}")
        examples = {"pre", "ul", "ol"} | ({"table", "equation"} if study else set())
        if tag == "p" and text.rstrip().endswith(":") and following not in examples:
            raise AssertionError(f"colon introduction needs a code block or list: {text.strip()}")


def main():
    import release_pins
    release_pins.check()
    pages = json.loads((ROOT / "pages.json").read_text())
    measurement_sections = 0
    for entry in pages:
        path = ROOT / "docs" / (entry["slug"] + ".html")
        page = Page()
        page.feed(path.read_text())
        footer = path.read_text().split('<footer>', 1)[1].split('</footer>', 1)[0]
        assert footer.count('Privacy-friendly analytics by <a href="https://plausible.io/data-policy">Plausible</a>: no cookies, no personal data') == 1, path.name
        assert footer.count('<a href="security.html#verify-fleetdiff">Manual release verification</a>') == 1, path.name
        check_reading_flow((ROOT / "pages" / (entry["slug"] + ".html")).read_text(), study=entry.get("kind") == "study")
        nav = path.read_text().split('<nav aria-label="Guides">', 1)[1].split('</nav>', 1)[0]
        assert nav.index('href="token-spike.html"') < nav.index('href="tokenmaxxing.html"') < nav.index('href="cardinality.html"'), path.name
        assert '>A token spike</a>' in nav and '>Tokenmaxxing</a>' in nav and '>Per-user metrics</a>' in nav, path.name
        assert '>LiteLLM spend</a>' in nav, path.name
        assert '>Row coverage</a>' in nav and '>Model what-if</a>' in nav, path.name
        assert nav.index('href="row-coverage.html"') < nav.index('href="routing.html"') < nav.index('href="what-if.html"'), path.name
        assert nav.index('href="litellm-spend.html"') < nav.index('href="row-coverage.html"') < nav.index('href="what-if.html"') < nav.index('href="session-budget.html"'), path.name
        assert '>Session budget</a>' in nav, path.name
        assert nav.index('href="litellm-spend.html"') < nav.index('href="session-budget.html"') < nav.index('href="cache-check.html"'), path.name
        assert '>Cache check</a>' in nav, path.name
        assert nav.index('href="litellm-spend.html"') < nav.index('href="cache-check.html"') < nav.index('href="cardinality.html"'), path.name
        assert '>All guides</a>' in nav and '>All questions</a>' not in nav, path.name
        assert '>Trace check</a>' in nav, path.name
        assert nav.index('href="anomalies.html"') < nav.index('href="traces-usage.html"') < nav.index('href="distinct-users.html"'), path.name
        measurement_sections += "measurement-notes" in page.ids
        if entry["slug"] != "index" and not entry.get("kind"):
            assert path.read_text().count('<summary>What the numbers mean</summary>') == 1, path.name
        else:
            assert '<summary>What the numbers mean</summary>' not in path.read_text(), path.name
        assert page.links.count("summaries.html#measurement-notes") == 1, path.name
        assert page.h1 == 1 and page.has_description, path.name
        title = entry.get("document_title", entry["title"] + " | LLM Measurement")
        assert f"<title>{html.escape(title)}</title>" in path.read_text(), path.name
        assert f'<h1>{html.escape(entry["title"])}</h1>' in path.read_text(), path.name
        assert f'<meta name="description" content="{html.escape(entry["description"])}">' in path.read_text(), path.name
        if entry.get("kind") != "evidence":
            source = (ROOT / "pages" / (entry["slug"] + ".html")).read_text()
            assert "v0.5.0" not in source and "v0.3.1" not in source and "0.2.2" not in source
        if entry["slug"] == "anomalies":
            assert '>chart 0.10.0</a>' in path.read_text()
        if entry["slug"] == "cardinality":
            assert entry["title"] == "How do I see LLM usage per user without a metric label for every user?"
            assert '<p class="lead">Keep user IDs out of your metric labels.' in path.read_text()
            for source in (
                "https://prometheus.io/docs/concepts/data_model/",
                "https://grafana.com/docs/grafana-cloud/platform/pricing-and-usage/metrics/",
                "https://docs.datadoghq.com/account_management/billing/custom_metrics/",
                "https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/cloudwatch_concepts.html",
                "https://github.com/llm-measurement/otelcol-genai-sketches/blob/v0.10.1/builder.yaml",
            ):
                assert source in page.links, source
        if entry["slug"] in {"token-spike", "cardinality", "anomalies", "litellm-spend", "traces-usage", "cache-check"}:
            source = (ROOT / "pages" / (entry["slug"] + ".html")).read_text()
            assert "/archive/refs/tags/v0.16.0.tar.gz" in source and "sh scripts/install.sh v0.16.0 ./release" in source
            assert "fleetdiff/v0.6.0" not in source
            if entry["slug"] == "traces-usage":
                traces = Blocks()
                traces.feed(source)
                assert len(traces.commands) == 1 and len(traces.own) == 1
                sample = traces.commands[0]["text"]
                assert "Public synthetic sample only" in sample
                assert ("./release/fleetdiff inspect --secret-env FLEETDIFF_PUBLIC_SAMPLE_KEY "
                        "examples/inspect/synthetic-traces.json") in sample
                assert "FLEETDIFF_PUBLIC_SAMPLE_KEY=" in sample
                assert "./bin/fleetdiff inspect ./traces.jsonl" in traces.own[0]["text"]
                assert "FLEETDIFF_PUBLIC_SAMPLE_KEY" not in traces.own[0]["text"]
                assert "--secret-env" not in traces.own[0]["text"]
                assert "go run" not in source and "Go 1.26" not in source
            if entry["slug"] == "cache-check":
                assert entry["title"] == "Prompt cache hit rate dropped after an update? Find whose uncached input grew"
                assert entry["document_title"] == entry["title"]
                assert entry["description"].startswith("Prompt cache hit rate dropped after an update?")
                assert len(entry["description"]) <= 155
                assert "--litellm-spend examples/litellm-spend/cache-drop.csv" in source
                assert "--group-by key" in source and "go run" not in source
                assert source.index('data-run="cache-check"') < source.index('data-output="cache-check"')
                assert "key-1: 80 -&gt; 700 uncached input tokens; change +620." in source
        if entry["slug"] == "session-budget":
            source = (ROOT / "pages/session-budget.html").read_text()
            assert "/archive/refs/tags/v0.16.0.tar.gz" in source and "sh scripts/install.sh v0.16.0 ./release" in source
            assert "--session-budget-usd 1.00" in source and "Redis" not in source
            for url in ("https://docs.litellm.ai/docs/a2a_iteration_budgets",
                        "https://github.com/BerriAI/litellm/issues/34732",
                        "https://github.com/BerriAI/litellm/issues/43190"):
                assert url in page.links, url
        if entry["slug"] in {"distinct-users", "tokenmaxxing"}:
            source = (ROOT / "pages" / (entry["slug"] + ".html")).read_text()
            assert "llm-sketchkit==0.3.0" in source and "v0.2.2" not in source
        if entry.get("kind") == "evidence":
            assert page.commands == 0, path.name
            assert 'id="reproduce"' in path.read_text(), path.name
        elif entry["slug"] != "index" and entry.get("kind") not in {"reference", "study"}:
            assert page.commands == 1, path.name
            if entry["slug"] != "litellm-spend":
                assert "?" in entry["title"], path.name
            context = GUIDE_CONTEXT[entry["slug"]]
            context = "<br>\n".join(html.escape(line, quote=False) for line in
                                    (context if isinstance(context, list) else [context]))
            notes_link = '<a href="summaries.html#measurement-notes">Measurement notes</a>'
            if entry["slug"] == "cache-check":
                notes_link += '. <a href="https://github.com/llm-measurement/fleetdiff/blob/v0.16.0/docs/CACHE.md">Cache measurements and limits</a>.'
            expected = (f'<p class="measurement-context">{context}<br>\n'
                        f'{notes_link}</p>')
            assert expected in path.read_text(), (path.name, "guide context must precede its notes link")
            assert path.read_text().count('class="measurement-context"') == 1, path.name
            source = (ROOT / "pages" / (entry["slug"] + ".html")).read_text()
            if entry["slug"] in PROSE_GUIDES:
                result = check_guide_prose(source, entry["title"],
                                          250 if entry["slug"] in {"litellm-spend", "langfuse-spend", "routing", "row-coverage"} else 200)
                print(f"PASS prose: {entry['slug']}: {result['visible_words']} visible words before sample")
            check_guide_flow(source, GUIDE_PATHS[entry["slug"]])
            parsed = Blocks()
            parsed.feed(source)
            assert parsed.own and all("git clone" not in b["text"] for b in parsed.own), path.name
        for link in page.links:
            target = urlsplit(link)
            if not target.scheme and (target.path or target.fragment):
                linked_path = path.parent / target.path if target.path else path
                if linked_path.is_dir():
                    linked_path = linked_path / "index.html"
                assert linked_path.is_file(), (path.name, link)
                if target.fragment:
                    linked_page = Page()
                    linked_page.feed(linked_path.read_text())
                    assert target.fragment in linked_page.ids, (path.name, link)
    assert measurement_sections == 1, "measurement notes must have one shared home"
    home = (ROOT / "docs/index.html").read_text().split('<ul class="questions">', 1)[1].split('</ul>', 1)[0]
    assert home.index('href="token-spike.html"') < home.index('href="tokenmaxxing.html"') < home.index('href="cardinality.html"')
    assert 'href="litellm-spend.html"' in home
    assert home.index('href="litellm-spend.html"') < home.index('href="row-coverage.html"') < home.index('href="what-if.html"') < home.index('href="session-budget.html"')
    assert home.index('href="row-coverage.html"') < home.index('href="routing.html"') < home.index('href="what-if.html"')
    assert home.index('href="litellm-spend.html"') < home.index('href="session-budget.html"') < home.index('href="cache-check.html"')
    assert home.index('href="litellm-spend.html"') < home.index('href="cache-check.html"') < home.index('href="cardinality.html"')
    assert home.index('href="anomalies.html"') < home.index('href="traces-usage.html"') < home.index('href="distinct-users.html"')
    assert '<h2>Guides</h2>' in (ROOT / "docs/index.html").read_text()
    for entry in pages:
        if entry["slug"] in {"token-spike", "tokenmaxxing", "what-if", "cache-check", "cardinality", "traces-usage"}:
            assert entry["description"] in html.unescape(home), entry["slug"]
        if entry["slug"] == "tokenmaxxing":
            guide = (ROOT / "docs" / (entry["slug"] + ".html")).read_text()
            assert f'<p class="lead">{entry["description"]}</p>' in html.unescape(guide), entry["slug"]
        if entry["slug"] == "token-spike":
            guide = (ROOT / "docs/token-spike.html").read_text()
            assert '<p class="lead">Compare two periods to see which users and sessions account for a token increase.</p>' in guide
    # Homepage teasers stay shorter than these guides' search-facing descriptions.
    for teaser in (
        "The same comparison straight from LiteLLM's spend logs, plus a check on whether the records are complete.",
        "Compare exported spend rows with LiteLLM's daily request counts and see any missing rows.",
    ):
        assert teaser in html.unescape(home), teaser
    assert ('<p class="lead">fleetdiff reads your LiteLLM spend logs and tells you what changed between the '
            'last two weeks: which models and keys drove it, and which records look incomplete. '
            'It runs on your machine and only reads.</p>') in (ROOT / "docs/litellm-spend.html").read_text()
    for slug in ("anomalies", "litellm-spend"):
        body = (ROOT / "pages" / (slug + ".html")).read_text()
        assert '<a href="traces-usage.html">Do my LLM traces record token usage and user IDs?</a>' in body, slug
    assert ('To see who uses the most overall, rather than who changed, see '
            '<a href="tokenmaxxing.html">Who is tokenmaxxing?</a>') in (ROOT / "docs/token-spike.html").read_text()
    assert ('To see who caused a jump between two periods, see '
            '<a href="token-spike.html">Which user is driving my token spike?</a>') in (ROOT / "docs/tokenmaxxing.html").read_text()
    homepage = (ROOT / "docs/index.html").read_text()
    assert homepage.index('Run it on your data') < homepage.index('Built for enterprise review') < homepage.index('<h2>Guides</h2>')
    assert 'Each guide runs released versions on synthetic examples.' not in homepage
    assert 'href="security.html"' in homepage
    urls = ET.parse(ROOT / "docs/sitemap.xml").findall("{*}url")
    assert len(urls) == len(pages)
    text_index = (ROOT / "docs/llms.txt").read_text()
    assert all(p["slug"] + ".html" in text_index for p in pages[1:])
    assert (ROOT / "docs/.nojekyll").exists()
    for name in STATIC_ROOT_FILES:
        assert (ROOT / "docs" / name).read_bytes() == (ROOT / name).read_bytes(), name
    guides = sum(p["slug"] != "index" and not p.get("kind") for p in pages)
    from langfuse_check import saved_verification
    langfuse = saved_verification(ROOT)
    verified = json.loads((ROOT / "evidence/verified.json").read_text())["results"] + [langfuse["sample"]]
    guide_slugs = {p["slug"] for p in pages if p["slug"] != "index" and not p.get("kind")}
    assert len(verified) == len(guide_slugs) and {r["page"] for r in verified} == guide_slugs
    for record in verified:
        blocks = Blocks()
        blocks.feed((ROOT / "pages" / (record["page"] + ".html")).read_text())
        assert len(blocks.commands) == 1
        command = blocks.commands[0]
        assert record["pass"] and record["exit"] == command["exit"], record["page"]
        assert record["command_sha256"] == hashlib.sha256(command["text"].encode()).hexdigest(), record["page"]
    own_document = json.loads((ROOT / "evidence/own-data-verified.json").read_text())
    from own_data import evidence_command, evidence_flags
    own_verified = own_document["results"] + langfuse["own"]
    actual = {}
    for slug in guide_slugs | {"index", "security"}:
        blocks = Blocks()
        blocks.feed((ROOT / "pages" / (slug + ".html")).read_text())
        for block in blocks.own:
            assert block["id"] not in actual
            actual[block["id"]] = (slug, block)
    assert len(actual) == len(own_verified)
    assert set(actual) == {r["block"] for r in own_verified}
    for record in own_verified:
        slug, block = actual[record["block"]]
        assert record["pass"] and record["page"] == slug and record["exit"] == block["exit"]
        assert record["command_sha256"] == hashlib.sha256(block["text"].encode()).hexdigest(), block["id"]
        flags = evidence_flags(block["id"])
        assert record.get("evidence_flags", []) == list(flags), block["id"]
        if flags:
            assert record["executed_command_sha256"] == hashlib.sha256(evidence_command(block).encode()).hexdigest(), block["id"]
    sql_blocks = {}
    for path in (ROOT / "pages").glob("*.html"):
        grants = Blocks()
        grants.feed(path.read_text())
        for block in grants.sql:
            assert block["id"] not in sql_blocks, "duplicate SQL block"
            sql_blocks[block["id"]] = block
    sql_records = [sql for record in own_verified
                   for sql in record.get("database", {}).get("sql_blocks", [])
                   if sql["block"] in sql_blocks]
    assert {r["block"] for r in sql_records} == set(sql_blocks), "unchecked published SQL"
    for record in sql_records:
        block = sql_blocks[record["block"]]
        assert record["pass"] and record["exit"] == 0
        assert record["command_sha256"] == hashlib.sha256(block["text"].encode()).hexdigest(), block["id"]
    configs = {}
    for path in (ROOT / "pages").glob("*.html"):
        parsed = Blocks()
        parsed.feed(path.read_text())
        for block in parsed.configs:
            assert block["id"] not in configs, "duplicate configuration block"
            configs[block["id"]] = (path.stem, block)
    config_records = own_document["config_records"]
    assert len(config_records) == len(configs)
    assert {r["block"] for r in config_records} == set(configs), "unchecked configuration"
    from config_checks import CONFIG_IMAGES, compose, platform_image
    for record in config_records:
        slug, block = configs[record["block"]]
        assert record["pass"] and record["page"] == slug
        assert record["config_sha256"] == hashlib.sha256(block["text"].encode()).hexdigest()
        if block["id"] in CONFIG_IMAGES:
            assert record["kind"] == "collector-validate"
            assert record["image"] == CONFIG_IMAGES[block["id"]]
            assert record["runtime_image"] in {
                record["image"], platform_image(block["id"], record["image_architecture"])}
            assert record["network"] == "none" and record["pull"] == "never"
            assert record["containers_removed"]
            assert record["composed_sha256"] == hashlib.sha256(compose(block)).hexdigest()
            published, negative = record["results"]
            assert published["case"] == "published" and published["pass"] and published["exit"] == 0
            assert published["configuration_sha256"] == record["composed_sha256"]
            assert negative["case"] == "negative" and negative["pass"] and negative["exit"] != 0
            assert negative["configuration_sha256"] != record["composed_sha256"]
        else:
            assert block["id"] == "what-if-workload-map" and record["kind"] == "fleetdiff-workload-map"
            command = next(r for r in own_verified if r["block"] == record["execution_block"])
            assert record["exit"] == command["exit"] == 0
            assert record["command_sha256"] == command["command_sha256"]
            assert record["stdout_sha256"] == command["stdout_sha256"]
    reviewer = Blocks()
    reviewer.feed((ROOT / "pages/security.html").read_text())
    release_verified = json.loads((ROOT / "evidence/release-review-verified.json").read_text())["results"]
    assert {r["block"] for r in release_verified} == {b["id"] for b in reviewer.review}
    for record in release_verified:
        block = next(b for b in reviewer.review if b["id"] == record["block"])
        assert record["pass"] and record["exit"] == 0
        assert record["command_sha256"] == hashlib.sha256(block["text"].encode()).hexdigest(), record["block"]
    visual = json.loads((ROOT / "evidence/contact-copy-visual-verified.json").read_text())
    assert all(r["colorScheme"] == "light" for r in visual["results"]), "light-only visual checks"
    assert {(r["slug"], r["width"]) for r in visual["results"]} == {
        (p["slug"], width) for p in pages for width in (1366, 390, 320)
    }, "all pages at laptop and mobile widths"
    for record in visual["results"]:
        assert (record["inputFirstVerified"] if record.get("newPage") else record["inputFirstUnchanged"]) and record["paletteUnchanged"]
        assert record["systemDarkRemainsLight"] and record["hoverPass"]
        assert record["keyboardPass"] and record["clipboardPass"] and record["contactPass"]
        assert record["qaTrackerStubbed"] and record["externalRequestsSent"] == 0
        assert record["contrastPairs"] and all(pair["ratio"] >= 4.5 for pair in record["contrastPairs"])
    for name, digest in visual["files"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, (name, "stale visual evidence")
    assert all(r["pass"] and r["geometry"]["width"] == r["geometry"]["scroll"] for r in visual["results"])
    from study_checks import check as check_studies
    check_studies(ROOT)
    assert any(r["slug"] == "litellm-spend" and r["width"] == 1366 and r["geometry"]["indexBottom"] < 768 for r in visual["results"])
    print(f"PASS: {len(pages)} pages, {guides} runnable guides, local links, sitemap, llms.txt and static root files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--own-data", action="store_true", help="execute published own-data commands with synthetic inputs and real PostgreSQL")
    parser.add_argument("--release-review", action="store_true", help="execute manual verification commands (requires trusted gh and cosign)")
    parser.add_argument("--release-pins", action="store_true", help="check fleetdiff tag pins and current collector release/advisory pins against live public data")
    parser.add_argument("--output", type=Path, default=ROOT / "evidence/local/own-data")
    parser.add_argument("--page", help="limit runtime verification to one page")
    args = parser.parse_args()
    if args.release_pins:
        import release_pins
        release_pins.check(live=True)
    elif args.release_review:
        import review_releases
        review_releases.check(args.output, args.page)
    elif args.own_data:
        import own_data
        own_data.check(args.output, args.page)
    else:
        main()
