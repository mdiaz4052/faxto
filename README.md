# faxto.music

Host for the faxto.music project.

Two things live here besides the pages: **your words**, which you write, and
**the catalog**, which writes itself. The homepage does not read either yet.
The new site does, and it is being built at
[faxto.music/next/](https://faxto.music/next/) until you decide to switch.

## Your words

Everything Apple cannot know about a release lives in one file per release, in
the `words/` folder: the one-line description, the story and the lyrics.

| File | Release |
|---|---|
| `words/sacrilegium.md` | Sacrilegium |
| `words/under-the-pines.md` | Under the Pines |
| ... | one per release, named after its title |

### Changing them

1. On GitHub, open the `words` folder and click the file.
2. Click the pencil at the top right of the file.
3. Edit, then press **Commit changes**.

That is all. A minute later the change is in `catalog/words.json`, which is
what the site will read.

### What a words file looks like

````markdown
---
line: One sentence that sits under the title.
home_line: An optional second sentence.
---

# Title

## Story

A paragraph.

Another paragraph.

## Lyrics

```text
first line
second line

next stanza
```
````

- **`line` and `home_line`** each take one line of text after the colon.
- **Story** paragraphs are separated by an empty line.
- **Lyrics** go between the two rows of three backticks. Line breaks and empty
  lines are kept exactly as you type them.
- **Albums** repeat a heading and a lyrics block per track, like
  `### 03 Mithras`. The number ties the lyrics to the track. The name after it
  is how the track will be shown, so your spelling wins over Apple's.
- The `# Title` line is only there for you. The real title comes from the
  catalog.
- `## Historia` and `## Letra` work in place of `## Story` and `## Lyrics`.

### When a new release comes out

The catalog picks it up by itself. A words file is created for it, empty, with
the track headings already in place, and GitHub opens an issue called
"Words needed: *title*" with a link straight to the file. Fill it in whenever
you are ready, then close the issue.

## The catalog keeps itself up to date

`catalog/catalog.json` lists every FaXto release: title, date, tracks, track
lengths, cover art and where it lives on each platform. Nobody edits it by
hand. A script rebuilds it from two places:

| Source | What it gives |
|---|---|
| Apple's public catalog | Which releases exist, dates, track lists, lengths, cover art |
| LANDR smart-link pages | The address on Spotify, YouTube Music, Amazon Music and Tidal |

### When it runs

- **By itself, every six hours**, on GitHub.
- **Whenever you change a words file.**
- **When you ask**: on GitHub, open the **Actions** tab, pick **Sync catalog**,
  press **Run workflow**.

Each run leaves a short report on its page in the Actions tab: a table of the
releases it found, which ones have words, and anything worth a look.

### What you might ever need to touch

Only `catalog/sources.json`, and only if a new release's links don't show up
by themselves. The script first tries `https://release.landr.com/<slug>` for
a new release, where the slug is the title in lowercase with dashes. If LANDR
gave the smart link a different address, add one line under `smart_links`:

```json
"under-the-pines": "https://release.landr.com/under-the-pines"
```

The name on the left is the release's `slug` from `catalog.json`.

For the first 45 days after a release, every run reads its smart link again,
so a service that lists it late shows up by itself.

### What it will not do

- **Delete a release.** If Apple returns nothing one day, the run fails and
  the catalog stays as it was.
- **Blank out a link.** If a smart-link page can't be read, yesterday's links
  stay.
- **Trust a wrong page.** A smart link is only used if it points at the same
  Apple release.
- **Rewrite your words.** The scripts only ever read the files in `words/`.
  The one thing they write there is the empty file for a new release.

### One thing GitHub does

GitHub pauses timers in a public repository that has had no activity for 60
days. Turning the timer back on is one click on the Actions tab.

## The new site, at /next/

`next/` is the redesign: the releases as glass windows, the catalog as a list,
your words in a pane beside it. It is three plain files and reads
`catalog/catalog.json` and `catalog/words.json` in the visitor's browser, so a
new release, a new cover or an edit to your words shows up there by itself.

- **Nothing links to it**, and it asks search engines not to list it. That one
  line in `next/index.html` comes out when it becomes the homepage.
- **Pressing play loads the store's own player** on the page, under the
  windows: Apple Music, Spotify or YouTube, whichever the visitor picked.
  Nothing from a store loads before that press. Apple Music can open a single
  movement; Spotify and YouTube open the whole release for now.
- **A link to one release** looks like `faxto.music/next/#/sacrilegium`, and to
  one movement like `#/sacrilegium/03`.
- **Each release's colour** is worked out from its cover in the browser.
- **The fonts** are in `next/fonts/` with their licence, so the page asks no
  other site for anything.

## Files

| Path | What it is |
|---|---|
| `words/` | Your words, one file per release. You edit these. |
| `catalog/catalog.json` | The catalog. Written by the script. |
| `catalog/words.json` | Your words, gathered into one file for the site. Written by the script. |
| `catalog/covers/` | Cover art, one file per release. Written by the script. |
| `catalog/sources.json` | The artist's Apple ID and any smart links given by hand. |
| `scripts/sync_catalog.py` | Builds the catalog. Plain Python, nothing to install. |
| `scripts/build_words.py` | Gathers the words. Plain Python, nothing to install. |
| `next/` | The new site, built beside the old one until you switch. |
| `tests/` | Checks for the scripts and the new site's file paths. `python -m unittest discover -s tests` |
| `.github/workflows/sync-catalog.yml` | The timer. |
