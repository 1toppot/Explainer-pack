# Explainer Pack

Explainer Pack is a zero-dependency CLI that turns an explainer-video
script into a storyboard, subtitles, thumbnail, and YouTube upload pack
with one command.

![Explainer Pack banner: script in, production pack out](assets/banner.svg)

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![CI](https://github.com/1toppot/explainer-pack/actions/workflows/ci.yml/badge.svg)](https://github.com/1toppot/explainer-pack/actions/workflows/ci.yml)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)
[![Zero dependencies](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](pyproject.toml)

[Quickstart](#quickstart) - [Outputs](#what-you-get) -
[Usage](#usage) - [Sample output](examples/sample-output/storyboard.md) -
[Contributing](CONTRIBUTING.md)

![Terminal demo: one build command writes nine output files](assets/demo.svg)

You write the script. The boring production paperwork - storyboard,
subtitle timing, chapters, thumbnail text, description, tags - takes
seconds instead of an evening. Everything runs offline on your machine:
no account, no API key, and your unpublished script never leaves your
computer.

## Quickstart

Requires Python 3.9 or newer. There is nothing else to install.

```bash
git clone https://github.com/1toppot/explainer-pack.git
cd explainer-pack
python3 -m pip install .
explainer-pack build examples/english-script.md --out out
```

Real output from that last command:

```text
Built explainer pack for: Why a "Limited Time" Offer Makes You Hurry
Scenes: 5  Sentences: 21  Words: 248  Estimated runtime: 1 min 39 sec
Wrote 9 files to out:
  out/storyboard.md
  out/subtitles.srt
  out/subtitles.vtt
  out/chapters.txt
  out/thumbnail.svg
  out/thumbnail-vertical.svg
  out/upload-pack.md
  out/teleprompter.txt
  out/manifest.json
```

If `pip install` refuses because your Python is externally managed
(common on recent Linux distributions), either use a virtual
environment or skip installing entirely. From the cloned folder this
also works, because the tool is pure standard-library Python:

```bash
PYTHONPATH=src python3 -m explainer_pack build examples/english-script.md --out out
```

On Windows PowerShell, set the path first with `$env:PYTHONPATH = "src"`,
then run `python -m explainer_pack build examples/english-script.md --out out`.

Want to see the results before running anything? The committed
[sample output](examples/sample-output/storyboard.md) was generated from
the [example script](examples/english-script.md) by the tool itself.

## What you get

| File | What it is for |
| --- | --- |
| `storyboard.md` | One row per scene: timing, narration, a visual suggestion matched to the words in that scene, and on-screen text |
| `subtitles.srt` | SubRip subtitles, wrapped to 42 characters and at most 2 lines per cue |
| `subtitles.vtt` | The same cues as WebVTT, for web players |
| `chapters.txt` | YouTube chapters from your headings, first line always `00:00`, at least 10 seconds apart (YouTube also needs at least 3 chapters; `check` warns when fewer survive) |
| `thumbnail.svg` | 1280x720 thumbnail with the title wrapped and auto-fitted |
| `thumbnail-vertical.svg` | 1080x1920 variant for Shorts and vertical video |
| `upload-pack.md` | Three title options, description skeleton with chapters, tags, hashtags, pinned comment, publish checklist |
| `teleprompter.txt` | Clean narration with scene markers and timestamps, ready to read aloud |
| `manifest.json` | Machine-readable summary of scenes, timing, and tags for your own scripts and renderers |

## Why creators use it

- **One command, instant output.** Script in, nine finished files out.
  No project setup, no render queue, no waiting on a cloud service.
- **Offline and private.** Zero dependencies, no network calls, no API
  key. Unpublished scripts and channel plans stay on your machine.
- **Headings become structure.** Write `## The problem` in Markdown and
  it becomes a storyboard scene and a YouTube chapter automatically.
- **Honest timing.** Runtime and subtitle cues are estimated from your
  narration speed, so you know the video length before you record.
- **Deterministic.** The same script always produces the same files, so
  outputs diff cleanly in git and never surprise you.
- **Language aware.** The sentence splitter handles English punctuation,
  abbreviations, and decimals, and also scripts that end sentences with
  the Bengali danda. Your narration does not have to be English.

## Usage

### Build a pack from your script

```bash
explainer-pack build my-script.md --out out
```

The title comes from your first `#` heading, or from the file name. Add
options when you want more control:

```bash
explainer-pack build my-script.md --out out \
  --title "Why Discounts Work" \
  --hook "Have you ever bought something you did not need?" \
  --channel "My Channel" \
  --wpm 140 \
  --tags "psychology,money"
```

`--wpm` is your narration speed in words per minute (default 150, most
narration sits between 130 and 170). It drives the runtime estimate,
subtitle timing, and chapter timestamps.

### Check a script before recording

```bash
explainer-pack check examples/english-script.md
```

```text
Script check: examples/english-script.md
Words: 248  Sentences: 21  Scenes: 5
Estimated runtime: 1 min 39 sec at 150 words per minute
Average sentence: 11.8 words  Longest sentence: 23 words
Hook in the opening: yes

No pacing or hook warnings. This script looks ready to record.
```

`check` warns when the opening has no hook, when sentences run over 25
words, when the average sentence is dense, when a long script has no
headings to chapter it by, when fewer than 3 YouTube chapters survive
the 10-second spacing rule, and when subtitle cues flash by faster
than 21 characters per second.

### Start from a template

```bash
explainer-pack init my-video
explainer-pack build my-video/script.md --out out
```

`init` creates a sample `script.md` plus an `explainer-pack.json` config
file holding your title, hook, channel, narration speed, and tags. When
a config file sits next to your script (or in the folder you run the
command from), `build` and `check` pick it up automatically; command
line options always win over the config.

## Writing scripts the tool understands

Plain text works, and Markdown works better:

```markdown
# Why Your Brain Loves a Discount

## The hook

Have you ever bought something you did not need, just because it was
40 percent off? You are not careless.

## The trick

A discount sign does not change the product. It changes the story your
brain tells about the price.
```

- The first `#` heading is the video title.
- Each `##` heading (or deeper) starts a scene and becomes a chapter.
  Headings are never read as narration, so they never appear in subtitles.
- Without headings, each paragraph becomes a scene.
- Bold, links, and lists are cleaned up before splitting, so Markdown
  decoration is never spoken by the teleprompter.
- Abbreviations (`Dr.`, `e.g.`, `U.S.`, `Jan.`), decimals (`3.5`), and
  ellipses do not split sentences by accident. An abbreviation that
  truly ends a sentence still splits before a pronoun or an
  imperative: "He moved to the U.S. He liked it." and "Meet at 3 p.m.
  Do not be late." are two sentences each.
- Setext headings (a title underlined with `===` or `---`) work too.
- Markdown tables, code fences, HTML comments, and link definitions
  are production notes, not narration. If a table is dropped or a
  code fence is never closed, the tool prints a warning instead of
  losing that text silently.

## Honest limitations

- Timing is an estimate from word count, not speech recognition. Nudge
  subtitle cues after recording if your delivery differs.
- Visual suggestions are keyword heuristics, not a director. They are a
  varied starting point for each scene, meant to be edited.
- Thumbnails are SVG. YouTube needs PNG or JPG, so export the SVG from
  a browser or design tool before uploading.
- Title options and tags are generated from your script's own words.
  Treat them as drafts, not strategy.
- An abbreviation before a capitalized noun does not split, even at a
  true sentence end ("He moved to the U.S. Congress was in session."
  stays one sentence), because the same shape is usually a
  continuation ("the U.S. Congress"). Pronoun and imperative starts
  do split.

## Roadmap

- Optional PNG thumbnail export with no new dependencies
- Per-scene shot types and B-roll notes in the storyboard
- A `shorts` mode that cuts a long script into vertical segments
- More sentence-splitting rules for additional languages
- Configurable thumbnail themes

Ideas and bug reports are welcome in
[Issues](https://github.com/1toppot/explainer-pack/issues).

## Contributing

Contributions are welcome, especially sentence-splitter edge cases,
visual-suggestion rules, and example scripts. The whole tool is Python
standard library only, and the test suite runs in well under a second:

```bash
python3 -m unittest discover -s tests
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the short version, and
[CHANGELOG.md](CHANGELOG.md) for what changed in each release.

## License

MIT. See [LICENSE](LICENSE). Use it for your channel, your classroom, or
your own tools - a link back is appreciated but not required.
