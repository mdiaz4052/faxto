# faxto.music

Host for the faxto.music project.

## The catalog keeps itself up to date

`catalog/catalog.json` lists every FaXto release: title, date, tracks, track
lengths, cover art and where it lives on each platform. Nobody edits it by
hand. A script rebuilds it from two places:

| Source | What it gives |
|---|---|
| Apple's public catalog | Which releases exist, dates, track lists, lengths, cover art |
| LANDR smart-link pages | The address on Spotify, YouTube Music, Amazon Music and Tidal |

The site does not read this file yet. That comes with the redesign.

### When it runs

- **By itself, every six hours**, on GitHub.
- **When you ask**: on GitHub, open the **Actions** tab, pick **Sync catalog**,
  press **Run workflow**.
- **On your own machine**, from this folder:

  ```
  python scripts/sync_catalog.py
  ```

  Add `--check` to see what would change without writing anything.

Each run leaves a short report on its page in the Actions tab: a table of the
releases it found and anything worth a look.

### What you might ever need to touch

Only `catalog/sources.json`, and only if a new release's links don't show up
by themselves. The script first tries `https://release.landr.com/<slug>` for
a new release, where the slug is the title in lowercase with dashes. If LANDR gave the smart link a different address, add one line
under `smart_links`:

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

### One thing GitHub does

GitHub pauses timers in a public repository that has had no activity for 60
days. Turning the timer back on is one click on the Actions tab.

### Files

| Path | What it is |
|---|---|
| `catalog/catalog.json` | The catalog. Written by the script. |
| `catalog/covers/` | Cover art, one file per release. Written by the script. |
| `catalog/sources.json` | The artist's Apple ID and any smart links given by hand. |
| `scripts/sync_catalog.py` | The script. Plain Python, nothing to install. |
| `tests/` | Checks for the script. `python -m unittest discover -s tests` |
| `.github/workflows/sync-catalog.yml` | The timer. |
