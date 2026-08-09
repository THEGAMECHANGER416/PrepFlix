<img src="src/prepflix/resources/prepflix.png" width="96" align="left" alt="PrepFlix logo" />

# PrepFlix

Remove flagged scenes from a movie or TV episode so the family can watch it, keeping every
audio track and subtitle perfectly in sync.

<br clear="left" />


Feed it a video file and a JSON list of scenes, get back `Movie.clean.mkv`.

```json
[
  { "id": 420, "start": 812348, "finish": 971701, "type": "Sex", "isPending": false },
  { "id": 421, "start": 1579393, "finish": 1587341, "type": "Nudity", "isPending": false }
]
```

`start` and `finish` are **milliseconds**. Lists come from
[getskipit.com](https://getskipit.com) — see [Five-minute start](#five-minute-start) — and
can be pasted straight into the app rather than saved to a file.

---

## Five-minute start

1. Download a [release](https://github.com/THEGAMECHANGER416/PrepFlix/releases), unzip it,
   run `PrepFlix.exe`.
2. Sign in to **[getskipit.com/dashboard](https://getskipit.com/dashboard)** and open your
   show or movie.
3. Take the id from the URL — `getskipit.com/tvshow/1396/1/1` → id `1396`, season `1`,
   episode `1` — and open the list in a new tab:

   ```
   https://getskipit.com/api/timestamps/episode/1396?seasonNumber=1&episodeNumber=1
   ```

4. Copy all of it.
5. In PrepFlix: drop in your video, press **Paste**, paste, **Use this list**.
6. Press **Clean up**. You get `Movie.clean.mkv` beside the original, about a minute later.

Details on each step below.

---

## Install

Download the latest [release](https://github.com/THEGAMECHANGER416/PrepFlix/releases) and
unzip it anywhere, then run `PrepFlix.exe`. No installer, no Python.

| Download | Size | Requires |
|---|---|---|
| `PrepFlix-x.y.z-win64.zip` | ~48 MB | FFmpeg on PATH — `winget install Gyan.FFmpeg` |
| `PrepFlix-x.y.z-win64-full.zip` | ~202 MB | nothing, FFmpeg is bundled |

Take the slim one unless you want a machine with zero setup. PrepFlix looks for a bundled
FFmpeg first and falls back to PATH, so the slim build works the moment FFmpeg is installed.

Windows may warn that the app is unrecognised — the executable is unsigned. Choose
**More info → Run anyway**, or build it yourself from source.

---

## The segment list

A JSON array of scenes to remove. Times are **milliseconds** from the start of the file.

| Field | Required | Meaning |
|---|---|---|
| `start` | yes | where the scene begins, in ms. `from` is accepted too |
| `finish` | yes | where it ends, in ms. `end` and `to` are accepted too |
| `type` | no | category name, e.g. `Sex`, `Nudity`, `Violence`. Free text; whatever names you use become the checkboxes in the UI. Defaults to `Unknown` |
| `isPending` | no | `true` marks a scene as unconfirmed. Excluded from cuts unless you tick the box. Defaults to `false` |
| `id` | no | your own identifier. PrepFlix does not use it |

A bare array is expected, but an object wrapping one under `segments`, `cuts`, `items`,
`data` or `results` is also accepted. Entries with a non-positive duration are discarded.
See [`docs/segments.example.json`](docs/segments.example.json).

### Where to get one

Lists come from [getskipit.com](https://getskipit.com), which needs a free account.

1. Sign in at **[getskipit.com/dashboard](https://getskipit.com/dashboard)**.
2. Open the show or movie you want.
3. Take the **id** out of the page URL. In `getskipit.com/tvshow/1396/1/1` the id is `1396`,
   then season `1`, episode `1`.
4. Open this in a new tab, swapping in your own id, season and episode:

   ```
   https://getskipit.com/api/timestamps/episode/1396?seasonNumber=1&episodeNumber=1
   ```

5. Select all the JSON and copy it.
6. In PrepFlix, press **Paste** on the segment card, paste, and click **Use this list**.

Stay signed in — the URL returns `401 Unauthorized` in a browser without your session.

**If that URL shape does not fit** (a movie rather than an episode, or the site changes),
get it from the network traffic instead: open the title's page, press `F12`, go to
**Network → Fetch/XHR**, reload, click the `timestamps` request, and copy its **Response**.

Paste the response exactly as it comes — it is already the array PrepFlix expects.

Two smaller notes: the default 0.5s padding means the timings only need to be roughly right,
not frame-accurate; and real scene lists are gitignored (`*.segments.json`, plus `media/`,
`segments/` and `lists/`) so timings for actual films never reach a public repo by accident.

> Please check getskipit.com's terms before redistributing lists you pull from it. Using
> them yourself is one thing; republishing their data is another.

---

## Quick start

```powershell
uv sync
uv run prepflix                                            # GUI
uv run prepflix --video "Movie.mkv" --json "Movie.json"    # CLI
```

Requires Python 3.11+ and FFmpeg on PATH (the packaged build bundles its own).

## Build the desktop app

```powershell
.\build.ps1 -Shortcut
```

Builds into `dist\`, installs to `%LOCALAPPDATA%\Programs\PrepFlix\`, and drops a desktop
shortcut pointing there. The result needs no Python and no FFmpeg on the machine it runs on.

| Command | Result |
|---|---|
| `.\build.ps1 -Shortcut` | FFmpeg bundled, installed, desktop shortcut |
| `.\build.ps1 -Slim` | no FFmpeg bundled; the app uses PATH |
| `.\build.ps1 -Package` | both variants zipped into `dist\release\`, ready to upload |

`-Package` also writes `THIRD-PARTY-NOTICES.txt` into the full archive, since the bundled
FFmpeg is GPLv3 and its licence and source pointer have to travel with the binaries.

The install step matters. `build.ps1` wipes `dist\` at the start of every build, so a
shortcut pointing into it breaks on each rebuild - and a shortcut whose target is missing
is exactly when Windows shows a generic icon instead of the app's own. Installing outside
the repo keeps the desktop icon stable across rebuilds.

The installed folder is around 520 MB, almost all of it the two static FFmpeg binaries;
zipped it comes to ~202 MB. `-Slim` produces a ~120 MB folder (~48 MB zipped) that uses the
machine's own FFmpeg instead - `locator.py` falls back to PATH automatically.

---

## How it works

Everything is driven by one derived value: the **keep-map**, the ordered list of intervals
that survive. Video, audio, subtitles and chapters are all retimed through that same map,
which is what guarantees they stay in sync with each other.

```
load JSON -> filter by category and isPending -> pad and clamp -> merge overlaps
          -> invert to keeps -> drop unplayable slivers -> KeepMap
```

### Two engines

| | Fast (default) | Precise |
|---|---|---|
| Method | stream copy + concat | full re-encode |
| Speed | ~30-60s for a 2h film | 10-40 min |
| Quality | bit-identical to source | one generation of loss |
| Accuracy | resumes at the next keyframe | frame-exact |

Fast mode can only resume on a keyframe, so it removes up to one extra GOP after each
flagged scene - never less than was asked for. Precise mode re-encodes, using NVENC, QSV or
AMF when available and falling back to libx264/libx265, and re-encodes audio to AAC because
filtered audio cannot be stream-copied.

Two FFmpeg behaviours shaped the fast engine, both confirmed by measurement:

* An input `-ss` aimed exactly at a keyframe seeks to the **previous** one, which would let
  the flagged scene back in. PrepFlix aims at the middle of the target GOP instead.
* An output `-t` is measured from the requested seek target, not the keyframe actually
  reached, so durations are computed against that same mid-GOP target.

Each finished segment is then measured, and the keep-map used for subtitles and chapters is
rebuilt from what was actually produced rather than what was planned.

### Subtitles

| Source | Handling |
|---|---|
| `Movie.srt`, `Movie.en.srt`, `.ass`, `.vtt` next to the video | retimed, muxed in |
| Embedded `subrip` / `ass` / `ssa` / `mov_text` / `webvtt` | extracted, retimed, muxed in |
| Embedded PGS / VobSub (image-based) | dropped, with a warning naming each track |

Cues inside a cut are dropped, cues straddling a boundary are clipped, and cues spanning a
whole cut are shortened - because removing a cut splices the surrounding footage directly
together. Language, title, `default` and `forced` flags are preserved, as is `.ass` styling.

### Chapters and verification

Chapter markers are projected through the keep-map and any that fall inside a cut are
dropped. After muxing, the output is probed and its duration compared against the keep-map;
a mismatch surfaces as a warning rather than a silent success.

---

## Architecture

Layered with dependency inversion. `domain` is pure Python with no I/O, `ports` are
Protocols, `adapters` implement them against FFmpeg and pysubs2, `services` orchestrate, and
`ui` only ever talks to services. `app.py` is the single place that names a concrete adapter.

```
src/prepflix/
  app.py            composition root - the only module that knows FFmpeg exists
  cli.py            headless entry point, drives the same service as the GUI
  config.py         settings, codec tables, well-known paths

  domain/           PURE - no subprocess, no filesystem, no Qt
    models.py       Segment, Interval, KeepMap, MediaInfo, Cue, JobSpec, JobResult
    timeline.py     TimelineBuilder, retime_chapters
    errors.py

  ports/            Protocols only
    media_probe.py  video_editor.py  subtitle_codec.py  progress.py

  adapters/
    ffmpeg/         locator, runner, progress_parser, probe,
                    copy_editor (fast), encode_editor (precise), encoder_select, muxer
    subtitles/      discovery, extractor, pysubs2_codec, retimer
    parsing/        segment_json

  services/         job_planner, edit_service, job_queue
  ui/               main_window, workers, theme, widgets/
```

Why this shape:

* **SRP** - `TimelineBuilder` only does interval math, `FfmpegRunner` only runs processes,
  `SubtitleRetimer` only shifts cues. Each is unit-testable alone.
* **OCP** - a new cut strategy is a new `VideoEditor`; a new subtitle format is a new codec.
* **LSP** - both editors are interchangeable behind `VideoEditor` and both return the
  keep-map they realized.
* **ISP** - four small protocols rather than one fat media service.
* **DIP** - services depend on protocols and receive collaborators by constructor injection.

---

## CLI reference

```
prepflix --video PATH --json PATH [options]

  --json PATH | -      segment list file, or '-' to read the JSON from stdin
  --out PATH           output file (default: <name>.clean.mkv beside the source)
  --engine fast|precise
  --padding SECONDS    safety margin on both ends of each cut (default 0.5)
  --include-pending    also cut entries marked isPending
  --types A,B          only cut these categories (default: all)
  --dry-run            plan and report without cutting
  -v, --verbose        show FFmpeg output
```

Example - a whole season:

```powershell
Get-ChildItem *.mkv | ForEach-Object {
    uv run prepflix --video $_.FullName --json ($_.BaseName + ".json")
}
```

---

## Development

```powershell
uv sync                        # create .venv and install everything, fully pinned
uv run pytest                  # 62 tests: unit + integration + headless UI
uv run pytest tests/unit -q    # fast, no FFmpeg needed
uv run ruff check .
uv run mypy
```

Dependencies are declared in `pyproject.toml` and locked in `uv.lock`; nothing installs
globally and `uv sync --frozen` reproduces the environment exactly.

### The icon

The logo is a play triangle with a diagonal slice cut out of it - a video, with a cut made
in it. It is drawn with QPainter rather than shipped as opaque binary art, so it has
readable source and can be re-tuned by editing numbers:

```powershell
uv run python tools\make_icon.py
```

That writes a multi-resolution `prepflix.ico` (16 through 256px) and a PNG preview into
`src\prepflix\resources\`. Sizes below 32px render a solid triangle - at 16px the slice
would be under a pixel wide and would read as a rendering artefact rather than a deliberate
cut. `build.ps1` regenerates the icon automatically if it is missing.

`tests/unit/test_icon.py` parses the shipped `.ico` back and checks its directory
structure, because hand-assembled binary formats fail silently - Windows just shows a blank
icon rather than an error.

The integration tests build a 60-second synthetic clip, cut a known window out of it, and
then assert the hard things: that sampled output frames are **byte-identical** to the source
frames the keep-map predicts, that no frame from inside a cut appears anywhere in the
output, and that subtitle cues land where they should.

Logs are written to `%LOCALAPPDATA%\PrepFlix\logs\prepflix.log`.

---

## Contributing

Issues and pull requests are welcome. Before opening a PR:

```powershell
uv run ruff check .
uv run mypy
uv run pytest
```

All three must pass; `build.ps1` runs them too and refuses to package otherwise. Keep the
layering intact — `domain\` stays free of I/O, services depend on `ports\` rather than on
concrete adapters, and anything touching FFmpeg belongs in `adapters\ffmpeg\`.

Especially useful contributions: macOS and Linux support (nothing in the core is
Windows-specific — the packaging and shortcut logic are), image-based subtitle handling, and
a documented way to source segment lists.

## Licence

[MIT](LICENSE). FFmpeg is separately licensed under the GPL; see the notice in the LICENSE
file and in `THIRD-PARTY-NOTICES.txt` inside any archive that bundles it.

## Known limits

* Image-based subtitles (PGS, VobSub) cannot be retimed as text and are dropped.
* Precise mode re-encodes audio to AAC; lossless tracks lose a generation.
* Very long GOPs (10s+) make Fast mode remove noticeably more than flagged. The plan shown
  before you run reflects the real cut, and Precise mode is one click away.
