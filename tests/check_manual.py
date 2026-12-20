"""Validate both languages and same-page switching after mkdocs build --strict."""
import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.switches = []
        self.menu = []
        self.features = []
        self.in_features = False
        self.subsections = []
        self.ids = set()
        self.lang = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "nav":
            self.in_features = "features" in values.get("class", "").split()
        if tag == "a" and self.in_features:
            self.features.append(values["href"])
        if tag == "html":
            self.lang = values["lang"]
        if "id" in values:
            self.ids.add(values["id"])
            if tag == "h2":
                self.subsections.append("#" + values["id"])
        if "switch-lang" in values.get("class", "").split():
            self.switches.append(values["href"])
        if "dropdown-item" in values.get("class", "").split() and "href" in values:
            self.menu.append(values["href"])
        for attr in ("href", "src"):
            if attr in values:
                self.links.append(values[attr])

    def handle_endtag(self, tag):
        if tag == "nav":
            self.in_features = False


def verify():
    sources = ROOT / "docs/manual"
    assert (SITE / "img/shot-rig-features.png").is_file()
    names = {p.stem for p in (sources / "en").glob("*.md")}
    assert names and names == {p.stem for p in (sources / "ru").glob("*.md")}
    pages = {}
    for lang in ("en", "ru"):
        for stem in names:
            en = SITE / (stem + ".html")
            ru = SITE / "ru" / en.name
            path, other = (en, ru) if lang == "en" else (ru, en)
            page = pages[path] = Page()
            page.feed(path.read_text(encoding="utf-8"))
            assert page.lang == lang, path
            if stem == "index":
                assert page.features == [
                    "blocks.html", "controls.html", "retarget.html", "dynamics.html", "export.html",
                ], (path, page.features)
            assert [(path.parent / s).resolve() for s in page.switches] == [other], path
            for topic in (
                "blocks", "parameters", "shortcuts",
                "retarget", "transfer", "bake", "bake-dynamics", "rig-export",
            ):
                assert topic + ".html" in page.menu, (path, topic)
                if stem == topic:
                    assert len(page.subsections) >= 2 and set(page.subsections) <= set(page.links), path
    for path, page in pages.items():
        for link in page.links:
            url = urlsplit(link)
            if url.scheme or url.netloc:
                continue
            target = (path.parent / unquote(url.path)).resolve() if url.path else path
            assert target.is_relative_to(SITE) and target.is_file(), (path, link)
            if target in pages and url.fragment:
                assert unquote(url.fragment) in pages[target].ids, (path, link)
    index = json.loads((SITE / "search/search_index.json").read_text(encoding="utf-8"))
    indexed = {d["location"].partition("#")[0] for d in index["docs"] if d["text"]}
    assert {p.relative_to(SITE).as_posix() for p in pages} <= indexed
    print(f"{len(pages)} pages: languages, links, switches and search index OK")


if __name__ == "__main__":
    verify()
