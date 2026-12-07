"""Tests for scripts/sync_catalog.py. No network: every page is a canned answer.

Run with:  python -m unittest discover -s tests -v
"""
import base64
import contextlib
import datetime
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import sync_catalog as sc  # noqa: E402

ARTIST = 111
SOURCES = {"artist": "Test Artist", "apple_artist_id": ARTIST, "country": "us", "smart_links": {}}


def album(cid, name, date, count, genre="Electronic"):
    return {
        "wrapperType": "collection", "collectionType": "Album", "artistId": ARTIST, "collectionId": cid,
        "collectionName": name, "releaseDate": date + "T08:00:00Z", "trackCount": count, "primaryGenreName": genre,
        "collectionViewUrl": f"https://music.apple.com/us/album/{sc.slugify(name)}/{cid}?uo=4",
        "artworkUrl100": f"https://is1-ssl.mzstatic.com/image/thumb/Music/v4/aa/bb/cc/{cid}.png/100x100bb.jpg",
    }


def song(cid, tid, number, name, ms):
    return {"wrapperType": "track", "kind": "song", "artistId": ARTIST, "collectionId": cid, "trackId": tid,
            "trackNumber": number, "discNumber": 1, "trackName": name, "trackTimeMillis": ms}


ALBUMS = [
    album(1001, "First Light", "2026-03-04", 2),
    album(1002, "Nos Creemos Algo - Single", "2026-08-12", 1, "Latin"),
]
SONGS = [
    song(1001, 5002, 2, "Second", 200000),
    song(1001, 5001, 1, "First", 100500),
    song(1002, 5003, 1, "Nos Creemos Algo", 97000),
]


def ffm_token(dest, service):
    raw = json.dumps({"ua": {}, "destUrl": dest, "srvc": service}).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def ffm_page(slug, apple_id, spotify_id="6rkEXSfyhpvt1oHVsy2HGL"):
    links = [
        (f"https://open.spotify.com/album/{spotify_id}", "spotify"),
        (f"https://geo.music.apple.com/us/album/{slug}-single/{apple_id}?app=music&ls=1&ct=FFM_x&at=1001", "apple"),
        ("https://music.youtube.com/playlist?list=OLAK5uy_abc-DEF&src=FFM&lid=1&cid=2", "youtubemusic"),
        ("https://music.amazon.com/albums/B0HF231Z68?ref=dm_ff&tag=featurefm-20", "amazon"),
        ("http://www.tidal.com/album/551899169", "tidal"),
    ]
    anchors = "".join(f'<a href="https://api.ffm.to/sl/e/c/{slug}?cd={ffm_token(d, s)}">x</a>' for d, s in links)
    return f"<html><head><title>Test Artist - {slug}</title></head><body>{anchors}</body></html>"


LINKFIRE_PAGE = """<html><body>
<a href="https://music.apple.com/us/album/1001?app=music&amp;at=1l3vpUI&amp;src=Linkfire&amp;ls=1">Apple</a>
<a href="https://open.spotify.com/album/1iCrezMRBaegmsbiQIgxqq?go=1&amp;utm_source=Original">Spotify</a>
<a href="https://music.youtube.com/playlist?list=OLAK5uy_nerU8uHn0rIq&amp;src=Linkfire">YTM</a>
<a href="https://music.amazon.com/albums/B0H5RLH7HJ?tag=linkfiregen&amp;ie=UTF8">Amazon</a>
<a href="http://www.tidal.com/album/534303954">Tidal</a>
<a href="https://open.spotify.com/artist/7v3TDgyyH9nCWJHdAFY1kE">Artist page, not a release</a>
</body></html>"""


class FakeWeb:
    """Stands in for the network. Unknown addresses fail like a 404 would."""

    def __init__(self, albums=ALBUMS, songs=SONGS, pages=None):
        self.albums, self.songs, self.pages = albums, songs, pages or {}
        self.calls = []

    def __call__(self, url, **_):
        self.calls.append(url)
        if url.startswith(sc.APPLE_LOOKUP):
            if self.albums is None:
                raise sc.FetchError("apple is down")
            if "entity=album" in url:
                results = [{"wrapperType": "artist", "artistId": ARTIST}] + self.albums
            elif f"id={ARTIST}" in url:
                results = [{"wrapperType": "artist", "artistId": ARTIST}] + self.songs
            else:
                cid = int(url.split("id=")[1].split("&")[0])
                results = [s for s in self.songs if s["collectionId"] == cid]
            return json.dumps({"resultCount": len(results), "results": results}).encode()
        if url in self.pages:
            return self.pages[url].encode()
        raise sc.FetchError(f"{url}: 404")


LONG_AFTER = datetime.date(2027, 6, 1)  # every fixture release is old news by then


def run(existing=None, sources=SOURCES, web=None, **kwargs):
    kwargs.setdefault("today", LONG_AFTER)
    return sc.sync(existing or {}, sources, get=web or FakeWeb(), pause=lambda _: None, **kwargs)


class Helpers(unittest.TestCase):
    def test_slugify_folds_accents_and_punctuation(self):
        self.assertEqual(sc.slugify("Nos Creemos Algo"), "nos-creemos-algo")
        self.assertEqual(sc.slugify("Canción: Ñu & Co."), "cancion-nu-co")
        self.assertEqual(sc.slugify("!!!"), "release")

    def test_split_title_reads_apple_suffixes(self):
        self.assertEqual(sc.split_title("Under the Pines - Single"), ("Under the Pines", "single"))
        self.assertEqual(sc.split_title("Four Songs - EP"), ("Four Songs", "ep"))
        self.assertEqual(sc.split_title("Sacrilegium"), ("Sacrilegium", "album"))
        self.assertEqual(sc.split_title("Hyphen - Not A Suffix"), ("Hyphen - Not A Suffix", "album"))

    def test_artwork_url_asks_for_a_large_jpeg(self):
        small = "https://is1-ssl.mzstatic.com/image/thumb/Music211/v4/88/90/ad/x/059442329217.png/100x100bb.jpg"
        self.assertTrue(sc.artwork_url(small).endswith("/059442329217.png/1200x1200bb.jpg"))

    def test_http_get_refuses_anything_but_https(self):
        for url in ("file:///etc/passwd", "http://example.com/x", "ftp://example.com/x"):
            with self.assertRaises(sc.FetchError):
                sc.http_get(url)


class Links(unittest.TestCase):
    def test_linkfire_page_with_direct_links(self):
        found = sc.extract_links(LINKFIRE_PAGE)
        self.assertEqual(found["spotify"], {"url": "https://open.spotify.com/album/1iCrezMRBaegmsbiQIgxqq", "id": "1iCrezMRBaegmsbiQIgxqq"})
        self.assertEqual(found["apple"]["id"], 1001)
        self.assertEqual(found["youtube_music"]["url"], "https://music.youtube.com/playlist?list=OLAK5uy_nerU8uHn0rIq")
        self.assertEqual(found["amazon"]["url"], "https://music.amazon.com/albums/B0H5RLH7HJ")
        self.assertEqual(found["tidal"]["url"], "https://tidal.com/album/534303954")

    def test_feature_fm_page_with_tokens(self):
        found = sc.extract_links(ffm_page("nos-creemos-algo", 1002))
        self.assertEqual(found["spotify"]["id"], "6rkEXSfyhpvt1oHVsy2HGL")
        self.assertEqual(found["apple"]["id"], 1002)
        self.assertEqual(found["youtube_music"]["id"], "OLAK5uy_abc-DEF")
        self.assertEqual(found["amazon"]["url"], "https://music.amazon.com/albums/B0HF231Z68")
        self.assertEqual(found["tidal"]["id"], "551899169")

    def test_tracking_parameters_are_dropped(self):
        for service, hit in sc.extract_links(LINKFIRE_PAGE).items():
            for junk in ("utm_", "tag=", "src=", "at="):
                self.assertNotIn(junk, hit["url"], service)

    def test_album_beats_track_and_artist_pages_are_ignored(self):
        page = '<a href="https://open.spotify.com/track/aaaaaaaaaaaaaaaaaaaaaa">t</a><a href="https://open.spotify.com/album/bbbbbbbbbbbbbbbbbbbbbb">a</a>'
        self.assertEqual(sc.extract_links(page)["spotify"]["id"], "b" * 22)
        self.assertEqual(sc.extract_links('<a href="https://open.spotify.com/artist/cccccccccccccccccccccc">x</a>'), {})

    def test_garbage_tokens_do_not_crash(self):
        self.assertEqual(sc.extract_links('<a href="https://api.ffm.to/sl/e/c/x?cd=not-base64-json">x</a>'), {})
        self.assertIsNone(sc.decode_ffm_token("%%%"))


class Sync(unittest.TestCase):
    def test_builds_catalog_newest_first_with_numbers(self):
        catalog, notes, warnings = run(read_links=False)
        self.assertEqual([r["slug"] for r in catalog["releases"]], ["nos-creemos-algo", "first-light"])
        self.assertEqual([r["number"] for r in catalog["releases"]], [2, 1])
        single, full = catalog["releases"]
        self.assertEqual((single["title"], single["kind"], single["date"], single["genre"]), ("Nos Creemos Algo", "single", "2026-08-12", "Latin"))
        self.assertEqual([t["title"] for t in full["tracks"]], ["First", "Second"])
        self.assertEqual(full["duration_ms"], 300500)
        self.assertEqual(full["links"]["apple"], "https://music.apple.com/us/album/first-light/1001")
        self.assertEqual(len(notes), 2)
        self.assertEqual(warnings, [])

    def test_skips_releases_by_other_artists(self):
        stranger = dict(album(2001, "Compilation", "2026-01-01", 1), artistId=999)
        catalog, _, _ = run(web=FakeWeb(albums=ALBUMS + [stranger]), read_links=False)
        self.assertNotIn("compilation", [r["slug"] for r in catalog["releases"]])

    def test_apple_failure_raises_and_changes_nothing(self):
        with self.assertRaises(sc.FetchError):
            run(web=FakeWeb(albums=None))
        with self.assertRaises(sc.FetchError):
            run(web=FakeWeb(albums=[]))

    def test_never_removes_a_release_apple_stops_listing(self):
        first, _, _ = run(read_links=False)
        second, _, warnings = run(existing=sc.tidy(first), web=FakeWeb(albums=ALBUMS[:1], songs=SONGS[:2]), read_links=False)
        self.assertEqual({r["slug"] for r in second["releases"]}, {"first-light", "nos-creemos-algo"})
        self.assertTrue(any("kept as it was" in w for w in warnings))

    def test_slug_stays_put_when_apple_renames_a_release(self):
        first, _, _ = run(read_links=False)
        renamed = [album(1001, "First Light (Deluxe)", "2026-03-04", 2), ALBUMS[1]]
        second, _, _ = run(existing=sc.tidy(first), web=FakeWeb(albums=renamed), read_links=False)
        by_id = {r["ids"]["apple"]: r for r in second["releases"]}
        self.assertEqual((by_id[1001]["slug"], by_id[1001]["title"]), ("first-light", "First Light (Deluxe)"))

    def test_two_releases_with_one_title_get_different_slugs(self):
        twins = [album(1, "Echo", "2025-05-05", 0), album(2, "Echo", "2026-06-06", 0)]
        catalog, _, _ = run(web=FakeWeb(albums=twins, songs=[]), read_links=False)
        self.assertEqual(len({r["slug"] for r in catalog["releases"]}), 2)

    def test_explicit_smart_link_fills_in_services(self):
        url = "https://artists.landr.com/first-light"
        sources = dict(SOURCES, smart_links={"first-light": url})
        catalog, notes, _ = run(sources=sources, web=FakeWeb(pages={url: LINKFIRE_PAGE}))
        release = next(r for r in catalog["releases"] if r["slug"] == "first-light")
        self.assertEqual(release["links"]["spotify"], "https://open.spotify.com/album/1iCrezMRBaegmsbiQIgxqq")
        self.assertEqual(release["links"]["smart"], url)
        self.assertEqual(release["links"]["apple"], "https://music.apple.com/us/album/first-light/1001")
        self.assertEqual(release["ids"]["spotify"], "1iCrezMRBaegmsbiQIgxqq")

    def test_guessed_smart_link_is_used_only_when_it_names_this_release(self):
        guess = sc.SMART_LINK_GUESS.format(slug="nos-creemos-algo")
        right, _, _ = run(web=FakeWeb(pages={guess: ffm_page("nos-creemos-algo", 1002)}))
        release = next(r for r in right["releases"] if r["slug"] == "nos-creemos-algo")
        self.assertEqual(release["ids"]["spotify"], "6rkEXSfyhpvt1oHVsy2HGL")
        wrong, _, _ = run(web=FakeWeb(pages={guess: ffm_page("nos-creemos-algo", 424242)}))
        release = next(r for r in wrong["releases"] if r["slug"] == "nos-creemos-algo")
        self.assertNotIn("spotify", release["links"])
        self.assertNotIn("smart", release["links"])

    def test_explicit_link_to_the_wrong_release_is_refused_with_a_warning(self):
        url = "https://artists.landr.com/whoops"
        sources = dict(SOURCES, smart_links={"nos-creemos-algo": url})
        catalog, _, warnings = run(sources=sources, web=FakeWeb(pages={url: LINKFIRE_PAGE}))
        release = next(r for r in catalog["releases"] if r["slug"] == "nos-creemos-algo")
        self.assertNotIn("spotify", release["links"])
        self.assertTrue(any("different Apple release" in w for w in warnings))

    def test_unreadable_smart_link_keeps_yesterdays_links(self):
        url = "https://artists.landr.com/first-light"
        sources = dict(SOURCES, smart_links={"first-light": url})
        first, _, _ = run(sources=sources, web=FakeWeb(pages={url: LINKFIRE_PAGE}))
        existing = sc.tidy(first)
        del existing["releases"][1]["links"]["youtube_music"]  # make it incomplete so the page is read again
        second, _, warnings = run(existing=existing, sources=sources, web=FakeWeb())
        release = next(r for r in second["releases"] if r["slug"] == "first-light")
        self.assertEqual(release["links"]["spotify"], "https://open.spotify.com/album/1iCrezMRBaegmsbiQIgxqq")
        self.assertTrue(any("could not read" in w for w in warnings))

    def test_fully_linked_releases_are_not_fetched_again(self):
        url = "https://artists.landr.com/first-light"
        sources = dict(SOURCES, smart_links={"first-light": url})
        first, _, _ = run(sources=sources, web=FakeWeb(pages={url: LINKFIRE_PAGE}))
        web = FakeWeb(pages={url: LINKFIRE_PAGE})
        run(existing=sc.tidy(first), sources=sources, web=web)
        self.assertNotIn(url, web.calls)

    def test_recent_release_is_read_again_to_catch_late_links(self):
        url = "https://artists.landr.com/first-light"
        sources = dict(SOURCES, smart_links={"first-light": url})
        early_page = LINKFIRE_PAGE.replace('<a href="http://www.tidal.com/album/534303954">Tidal</a>', "")
        first, _, _ = run(sources=sources, web=FakeWeb(pages={url: early_page}))
        self.assertNotIn("tidal", next(r for r in first["releases"] if r["slug"] == "first-light")["links"])
        ten_days_in = datetime.date(2026, 3, 14)
        second, notes, _ = run(existing=sc.tidy(first), sources=sources, web=FakeWeb(pages={url: LINKFIRE_PAGE}), today=ten_days_in)
        release = next(r for r in second["releases"] if r["slug"] == "first-light")
        self.assertEqual(release["links"]["tidal"], "https://tidal.com/album/534303954")
        self.assertTrue(any("links found for tidal" in n for n in notes))

    def test_same_input_gives_byte_identical_output(self):
        first, _, _ = run(read_links=False)
        second, _, _ = run(existing=json.loads(sc.dump(first)), read_links=False)
        self.assertEqual(sc.dump(first), sc.dump(second))
        self.assertNotIn("_artwork", sc.dump(first))


class Covers(unittest.TestCase):
    JPEG = b"\xff\xd8\xff" + b"\x00" * 6000

    def release(self):
        return {"slug": "first-light", "title": "First Light", "_artwork": "https://is1-ssl.mzstatic.com/a/1001.png/1200x1200bb.jpg"}

    def test_cover_is_saved_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, release, calls = Path(tmp), self.release(), []

            def get(url, **_):
                calls.append(url)
                return self.JPEG

            self.assertIn("cover saved", sc.ensure_cover(release, root, get=get))
            self.assertEqual(release["cover"], "catalog/covers/first-light.jpg")
            self.assertEqual((root / release["cover"]).read_bytes(), self.JPEG)
            self.assertIsNone(sc.ensure_cover(release, root, get=get))
            self.assertEqual(len(calls), 1)

    def test_same_picture_on_another_apple_host_is_not_fetched_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, release = Path(tmp), self.release()
            sc.ensure_cover(release, root, get=lambda url, **_: self.JPEG)
            saved_source = release["cover_source"]
            release["_artwork"] = saved_source.replace("is1-ssl", "is4-ssl")

            def must_not_fetch(url, **_):
                raise AssertionError("fetched a cover it already had")

            self.assertIsNone(sc.ensure_cover(release, root, get=must_not_fetch))
            self.assertEqual(release["cover_source"], saved_source)

    def test_cover_must_be_a_jpeg_from_apple(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(sc.FetchError):
                sc.ensure_cover(self.release(), Path(tmp), get=lambda url, **_: b"<html>blocked</html>" * 400)
            elsewhere = dict(self.release(), _artwork="https://example.com/1200x1200bb.jpg")
            with self.assertRaises(sc.FetchError):
                sc.ensure_cover(elsewhere, Path(tmp), get=lambda url, **_: self.JPEG)


class EndToEnd(unittest.TestCase):
    """main() against a throwaway folder: what actually lands on disk."""

    JPEG = b"\xff\xd8\xff" + b"\x01" * 6000

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "catalog").mkdir()
        url = "https://artists.landr.com/first-light"
        sources = dict(SOURCES, smart_links={"first-light": url})
        (self.root / "catalog" / "sources.json").write_text(json.dumps(sources), encoding="utf-8")
        self.pages = {url: LINKFIRE_PAGE}
        self.catalog_path = self.root / "catalog" / "catalog.json"

    def tearDown(self):
        self.tmp.cleanup()

    def web(self, **kwargs):
        fake = FakeWeb(pages=self.pages, **kwargs)

        def get(url, **_):
            if "mzstatic.com" in url:
                fake.calls.append(url)
                return self.JPEG
            return fake(url)

        get.calls = fake.calls
        return get

    def go(self, *flags, **kwargs):
        get = self.web(**kwargs)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = sc.main(["--root", str(self.root), *flags], get=get, today=LONG_AFTER)
        return code, get.calls

    def test_first_run_writes_catalog_and_covers(self):
        code, _ = self.go()
        self.assertEqual(code, 0)
        catalog = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        self.assertEqual(catalog["schema"], 1)
        self.assertEqual(catalog["artist"], {"name": "Test Artist", "apple_id": ARTIST})
        self.assertEqual([r["slug"] for r in catalog["releases"]], ["nos-creemos-algo", "first-light"])
        for release in catalog["releases"]:
            self.assertEqual((self.root / release["cover"]).read_bytes(), self.JPEG)
            self.assertTrue(release["cover_source"].endswith("1200x1200bb.jpg"))
        self.assertIn("spotify", catalog["releases"][1]["links"])

    def test_second_run_changes_nothing_and_refetches_no_covers(self):
        self.go()
        before = self.catalog_path.read_bytes()
        stamp = self.catalog_path.stat().st_mtime_ns
        code, calls = self.go()
        self.assertEqual(code, 0)
        self.assertEqual(self.catalog_path.read_bytes(), before)
        self.assertEqual(self.catalog_path.stat().st_mtime_ns, stamp)
        self.assertFalse([c for c in calls if "mzstatic.com" in c])

    def test_check_mode_writes_nothing(self):
        code, _ = self.go("--check")
        self.assertEqual(code, 0)
        self.assertFalse(self.catalog_path.exists())
        self.assertFalse((self.root / "catalog" / "covers").exists())

    def test_apple_outage_fails_the_run_and_leaves_the_file_alone(self):
        self.go()
        before = self.catalog_path.read_bytes()
        code, _ = self.go(albums=None)
        self.assertEqual(code, 1)
        self.assertEqual(self.catalog_path.read_bytes(), before)

    def test_a_new_release_appears_without_disturbing_the_others(self):
        self.go()
        before = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        newer = ALBUMS + [album(1003, "Under the Pines - Single", "2026-12-03", 1, "Bass")]
        songs = SONGS + [song(1003, 5004, 1, "Under the Pines", 144000)]
        code, _ = self.go(albums=newer, songs=songs)
        after = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(after["releases"][0]["slug"], "under-the-pines")
        self.assertEqual(after["releases"][0]["number"], 3)
        self.assertEqual(after["releases"][1:], before["releases"])
        self.assertTrue((self.root / "catalog" / "covers" / "under-the-pines.jpg").exists())


if __name__ == "__main__":
    unittest.main()
