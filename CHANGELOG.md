# Changelog

All notable changes to Explainer Pack are documented here. The format
follows Keep a Changelog, and versions follow semantic versioning.

## [Unreleased]

### Fixed

- Audit cycle 3: an abbreviation before an imperative now ends the
  sentence ("Meet at 3 p.m. Do not be late."), while person titles
  ("Dr. Bring called") and noun continuations stay merged; Markdown
  tables without leading pipes, unclosed code fences, and unclosed
  HTML comments now produce a printed warning instead of silently
  dropping text; reference-style links, footnotes, autolinks, inline
  HTML, and link definitions are no longer read as narration;
  storyboard visuals gained countdown and loss-aversion rules (the
  sample storyboard no longer suggests a price tag for a countdown
  scene); generated tags always include the generic discovery tags
  and skip generic scene titles such as "the hook"; the example
  script no longer claims a precise 3.5-second reaction time.
- Audit cycle 1: subtitle cues no longer drop words when a chunk
  wraps to three lines (the committed sample output was missing the
  word "exactly"), WebVTT text is escaped, YAML front matter and
  production notes are no longer read as narration, danda sentence
  endings work without a following space, chapters are at least
  10 seconds apart so YouTube accepts them, thumbnail truncation is
  marked with an ellipsis, and bad config value types produce a
  friendly error instead of a traceback.
- Audit cycle 2: Python 3.9 compatibility (the output writer used a
  3.10-only `Path.write_text` argument, so the advertised 3.9 support
  would have crashed), month abbreviations and abbreviation-at-
  sentence-end splitting, setext headings, `check` warnings for fewer
  than 3 YouTube chapters and subtitle cues over 21 characters per
  second, whitespace/newline sanitizing of title/hook/channel options,
  BOM-tolerant config files with unknown-option warnings, no partial
  output pack when a target name is blocked by a folder, tag
  sanitizing, and `snake_case` words no longer mangled by Markdown
  cleanup. Removed the unused `visual_suggestion()` helper.

## [1.0.0] - 2026-12-22

### Added

- `build` command: one command turns a Markdown or plain-text script
  into nine files - storyboard, SRT and WebVTT subtitles, YouTube
  chapters, 1280x720 and 1080x1920 SVG thumbnails, an upload pack with
  three title options, a teleprompter file, and a JSON manifest.
- `check` command: runtime estimate at a configurable narration speed,
  with hook, long-sentence, density, and structure warnings.
- `init` command: scaffolds a sample script and an
  `explainer-pack.json` config file, refusing to overwrite by default.
- Sentence splitter with abbreviation, decimal, ellipsis, initial, and
  closing-quote handling, plus Bengali danda support for scripts that do
  not end sentences with English full stops.
- Markdown awareness: the first level-1 heading becomes the title, other
  headings become scenes and chapters, and decoration is stripped from
  narration.
- Keyword-based visual suggestions that vary per scene instead of
  repeating one placeholder.
- Subtitle wrapping at 42 characters and at most 2 lines per cue, with
  long sentences split at clause boundaries.
- Friendly English errors with non-zero exit codes for missing files,
  empty scripts, bad config, and out-of-range narration speed.
- Example script with committed sample output, a 51-test unittest
  suite, and CI across Python 3.9 to 3.13 including a clean-install
  smoke test.
