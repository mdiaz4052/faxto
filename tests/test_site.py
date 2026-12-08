"""The preview site under next/ is plain files. These tests catch a broken path
before a visitor does: every local file the page asks for has to exist."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "next"


def local(ref: str) -> bool:
    return not re.match(r"^(?:[a-z]+:|//|#)", ref)


class SiteFiles(unittest.TestCase):
    def test_page_references_exist(self):
        html = (SITE / "index.html").read_text(encoding="utf-8")
        refs = [r for r in re.findall(r'(?:href|src)="([^"]+)"', html) if local(r)]
        self.assertIn("site.css", refs)
        self.assertIn("site.js", refs)
        for ref in refs:
            target = (SITE / ref.split("#")[0].split("?")[0]).resolve()
            self.assertTrue(target.exists(), f"index.html points at a missing file: {ref}")

    def test_stylesheet_references_exist(self):
        css = (SITE / "site.css").read_text(encoding="utf-8")
        refs = [r.strip("\"'") for r in re.findall(r"url\(([^)]+)\)", css)]
        self.assertTrue(refs, "expected the fonts to be referenced")
        for ref in refs:
            if local(ref) and not ref.startswith("data:"):
                self.assertTrue((SITE / ref).exists(), f"site.css points at a missing file: {ref}")

    def test_data_root_reaches_the_catalog(self):
        html = (SITE / "index.html").read_text(encoding="utf-8")
        root = re.search(r'data-root="([^"]*)"', html)
        self.assertIsNotNone(root, "index.html must say where the site root is")
        base = (SITE / root.group(1)).resolve()
        self.assertTrue((base / "catalog" / "catalog.json").exists())
        self.assertTrue((base / "catalog" / "words.json").exists())

    def test_no_store_player_ships_with_the_page(self):
        # The promise to visitors: nothing from a store loads until they press play.
        html = (SITE / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("<iframe", html.lower())
        remote = [r for r in re.findall(r'(?:href|src)="([^"]+)"', html) if re.match(r"^(?:https?:)?//", r)]
        self.assertEqual(remote, [], "index.html should not load anything from another site")

    def test_players_come_only_from_the_three_stores(self):
        js = (SITE / "site.js").read_text(encoding="utf-8")
        hosts = set(re.findall(r"https://([a-z0-9.-]+\.[a-z]{2,})", js))
        allowed = {"open.spotify.com", "www.youtube-nocookie.com"}
        self.assertTrue(hosts <= allowed, f"unexpected hosts in site.js: {sorted(hosts - allowed)}")
        self.assertIn("embed.music.apple.com", js)

    def test_script_reads_the_files_the_sync_writes(self):
        js = (SITE / "site.js").read_text(encoding="utf-8")
        self.assertIn("catalog/catalog.json", js)
        self.assertIn("catalog/words.json", js)


if __name__ == "__main__":
    unittest.main()
