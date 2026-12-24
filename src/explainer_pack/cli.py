"""Command line interface for Explainer Pack.

Three commands:

- build: turn a script into a storyboard, subtitles, chapters,
  thumbnails, an upload pack, a teleprompter file, and a JSON manifest.
- check: estimate runtime and warn about hook and pacing problems.
- init: scaffold a sample script and a config file to edit.

User mistakes (missing file, empty script, bad words-per-minute value)
produce a short English error message and a non-zero exit code, never a
Python traceback.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import (
    ExplainerError,
    __version__,
    build_pack,
    check_script,
    format_duration,
    parse_script,
    title_from_filename,
    validate_wpm,
)

DEFAULT_WPM = 150
CONFIG_NAME = "explainer-pack.json"

SAMPLE_SCRIPT = """# Why Your Brain Loves a Discount

## The hook

Have you ever bought something you did not need, just because it was
40 percent off? You are not careless. Your brain was doing exactly what
it evolved to do.

## The trick

A discount sign does not change the product. It changes the story your
brain tells about the price. The crossed-out number becomes an anchor.
The lower number feels like a win, even when it is not one.

## What to do instead

Before you buy, ask one question: would I pay the full price for this?
If the answer is no, the discount is not saving you money. It is
spending your money for you.

## The takeaway

A sale is only a saving when you needed the thing in the first place.
Remember that, and the next red sign will have much less power over you.
"""

SAMPLE_CONFIG = {
    "title": "Why Your Brain Loves a Discount",
    "hook": "Have you ever bought something you did not need?",
    "channel": "",
    "wpm": 150,
    "tags": ["psychology", "money", "explainer"],
}


def _load_config(explicit_path, script_path):
    """Load config JSON from --config, else next to the script, else cwd."""
    candidates = []
    if explicit_path:
        candidates.append(Path(explicit_path))
    elif script_path:
        candidates.append(Path(script_path).parent / CONFIG_NAME)
        candidates.append(Path.cwd() / CONFIG_NAME)
    for candidate in candidates:
        if candidate.is_file():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeDecodeError) as error:
                raise ExplainerError(
                    "Could not read config file %s: %s" % (candidate, error))
            except json.JSONDecodeError as error:
                raise ExplainerError(
                    "Config file %s is not valid JSON: %s"
                    % (candidate, error))
            if not isinstance(data, dict):
                raise ExplainerError(
                    "Config file %s must contain a JSON object." % candidate)
            unknown = sorted(set(data) - {"title", "hook", "channel",
                                           "wpm", "tags"})
            if unknown:
                # A typo such as "titel" would otherwise be silently
                # ignored and the user would never know why their
                # setting did nothing.
                print("Warning: ignoring unknown config option(s) %s "
                      "in %s. Known options: title, hook, channel, "
                      "wpm, tags." % (", ".join(unknown), candidate),
                      file=sys.stderr)
            return data
        elif explicit_path:
            raise ExplainerError("Config file not found: %s" % candidate)
    return {}


def _read_script(path_text):
    path = Path(path_text)
    if not path.exists():
        raise ExplainerError(
            "Script file not found: %s\n"
            "Check the path, or run 'explainer-pack init' to create a "
            "sample script." % path)
    if path.is_dir():
        raise ExplainerError(
            "%s is a folder, not a script file. Pass the script file "
            "inside it." % path)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ExplainerError(
            "Could not read %s as UTF-8 text. Save the script as UTF-8 "
            "and try again." % path)
    except OSError as error:
        raise ExplainerError("Could not read %s: %s" % (path, error))
    script = parse_script(text)
    if not script.sentences:
        raise ExplainerError(
            "No narration found in %s. The file is empty, or it contains "
            "only headings. Add at least one sentence of script and try "
            "again." % path)
    return path, script


def _config_text(config, key):
    value = config.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ExplainerError(
            "Config option %r must be text, got %s. Fix "
            "explainer-pack.json and try again."
            % (key, type(value).__name__))
    return value


def _clean_option(value):
    """Collapse whitespace in a title/hook/channel option.

    A title of only spaces used to produce a blank thumbnail and
    upload pack, and a title containing a newline injected stray
    headings into the generated Markdown.
    """
    return " ".join(str(value).split()) if value else ""


def _resolve_options(args, config, script, script_path):
    title = _clean_option(getattr(args, "title", None)) \
        or _clean_option(_config_text(config, "title")) \
        or script.document_title or title_from_filename(script_path)
    hook = _clean_option(getattr(args, "hook", None)) \
        or _clean_option(_config_text(config, "hook"))
    channel = _clean_option(getattr(args, "channel", None)) \
        or _clean_option(_config_text(config, "channel"))
    wpm_value = getattr(args, "wpm", None)
    if wpm_value is None:
        wpm_value = config.get("wpm", DEFAULT_WPM)
    wpm = validate_wpm(wpm_value)
    tags = []
    if getattr(args, "tags", None):
        tags = [tag.strip() for tag in args.tags.split(",") if tag.strip()]
    elif config.get("tags") is not None:
        if not isinstance(config["tags"], list) or not all(
                isinstance(tag, str) for tag in config["tags"]):
            raise ExplainerError(
                "Config option 'tags' must be a list of text tags, "
                "for example [\"psychology\", \"money\"].")
        tags = list(config["tags"])
    return title, hook, channel, wpm, tags


def _write_text(path, content):
    # Path.write_text(newline=...) only exists on Python 3.10+, and
    # this tool supports 3.9. Opening with newline="\n" also keeps
    # line endings identical on Windows, which the deterministic
    # output promise depends on.
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def command_build(args) -> int:
    script_path, script = _read_script(args.script)
    config = _load_config(args.config, script_path)
    title, hook, channel, wpm, tags = _resolve_options(
        args, config, script, script_path)
    out_dir = Path(args.out)
    if out_dir.exists() and not out_dir.is_dir():
        raise ExplainerError(
            "Output path %s exists and is not a folder. Choose another "
            "--out folder." % out_dir)
    for warning in script.warnings:
        print("Warning: %s" % warning, file=sys.stderr)
    outputs = build_pack(
        script, title=title, wpm=wpm, hook=hook, channel=channel,
        extra_tags=tags, source_name=script_path.name)
    blocked = [name for name in outputs
               if (out_dir / name).exists()
               and not (out_dir / name).is_file()]
    if blocked:
        raise ExplainerError(
            "Cannot write %s in %s: a folder with that name already "
            "exists there. Move it aside and try again."
            % (", ".join(blocked), out_dir))
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        for name, content in outputs.items():
            _write_text(out_dir / name, content)
    except OSError as error:
        raise ExplainerError(
            "Could not write output files to %s: %s" % (out_dir, error))
    manifest = json.loads(outputs["manifest.json"])
    print("Built explainer pack for: %s" % title)
    print("Scenes: %d  Sentences: %d  Words: %d  Estimated runtime: %s"
          % (manifest["scene_count"], manifest["sentence_count"],
             manifest["word_count"], manifest["estimated_duration"]))
    print("Wrote %d files to %s:" % (len(outputs), out_dir))
    for name in outputs:
        print("  %s" % (out_dir / name))
    return 0


def command_check(args) -> int:
    script_path, script = _read_script(args.script)
    config = _load_config(args.config, script_path)
    _title, _hook, _channel, wpm, _tags = _resolve_options(
        args, config, script, script_path)
    report = check_script(script, wpm)
    print("Script check: %s" % script_path)
    print("Words: %d  Sentences: %d  Scenes: %d"
          % (report["word_count"], report["sentence_count"],
             report["scene_count"]))
    print("Estimated runtime: %s at %s words per minute"
          % (format_duration(report["duration_seconds"]),
             int(wpm) if float(wpm).is_integer() else wpm))
    print("Average sentence: %.1f words  Longest sentence: %d words"
          % (report["average_sentence_words"],
             report["longest_sentence_words"]))
    print("Hook in the opening: %s" % ("yes" if report["has_hook"] else "no"))
    if report["warnings"]:
        print("")
        print("Warnings:")
        for warning in report["warnings"]:
            print("  - %s" % warning)
    else:
        print("")
        print("No pacing or hook warnings. This script looks ready to record.")
    return 0


def command_init(args) -> int:
    target = Path(args.directory)
    if target.exists() and not target.is_dir():
        raise ExplainerError(
            "%s exists and is not a folder. Choose another folder for "
            "init." % target)
    script_file = target / "script.md"
    config_file = target / CONFIG_NAME
    existing = [path for path in (script_file, config_file) if path.exists()]
    if existing and not args.force:
        names = ", ".join(str(path) for path in existing)
        raise ExplainerError(
            "Refusing to overwrite existing file(s): %s. "
            "Use --force if you really want to replace them." % names)
    config = dict(SAMPLE_CONFIG)
    sample_script = SAMPLE_SCRIPT
    clean_title = _clean_option(args.title)
    if clean_title:
        config["title"] = clean_title
        # Keep the script heading and the config title in agreement.
        sample_script = sample_script.replace(
            "# Why Your Brain Loves a Discount",
            "# " + clean_title, 1)
    try:
        target.mkdir(parents=True, exist_ok=True)
        _write_text(script_file, sample_script)
        _write_text(config_file, json.dumps(config, indent=2) + "\n")
    except OSError as error:
        raise ExplainerError(
            "Could not create starter files in %s: %s" % (target, error))
    print("Created starter files:")
    print("  %s" % script_file)
    print("  %s" % config_file)
    print("")
    print("Next steps:")
    print("  1. Edit %s with your own script." % script_file)
    print("  2. Run: explainer-pack check %s" % script_file)
    print("  3. Run: explainer-pack build %s --out out" % script_file)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="explainer-pack",
        description="Turn an explainer-video script into a storyboard, "
                    "subtitles, chapters, thumbnails, and a YouTube "
                    "upload pack with one command. Zero dependencies, "
                    "fully offline.",
    )
    parser.add_argument("--version", action="version",
                        version="explainer-pack %s" % __version__)
    subparsers = parser.add_subparsers(dest="command", metavar="command")

    build = subparsers.add_parser(
        "build", help="build all output files from a script")
    build.add_argument("script", help="script file (.md or .txt)")
    build.add_argument("--out", default="out",
                       help="output folder (default: out)")
    build.add_argument("--title", default=None,
                       help="video title (default: first heading, then "
                            "the file name)")
    build.add_argument("--hook", default=None,
                       help="hook line for the thumbnail and description")
    build.add_argument("--channel", default=None, help="channel name")
    build.add_argument("--wpm", default=None,
                       help="narration speed in words per minute, "
                            "40 to 400 (default: 150)")
    build.add_argument("--tags", default=None,
                       help="comma-separated extra tags, for example "
                            "'psychology,money'")
    build.add_argument("--config", default=None,
                       help="path to an explainer-pack.json config file")
    build.set_defaults(handler=command_build)

    check = subparsers.add_parser(
        "check", help="estimate runtime and warn about pacing problems")
    check.add_argument("script", help="script file (.md or .txt)")
    check.add_argument("--wpm", default=None,
                       help="narration speed in words per minute, "
                            "40 to 400 (default: 150)")
    check.add_argument("--config", default=None,
                       help="path to an explainer-pack.json config file")
    check.set_defaults(handler=command_check)

    init = subparsers.add_parser(
        "init", help="create a sample script and config file")
    init.add_argument("directory", nargs="?", default=".",
                      help="folder to create the files in (default: .)")
    init.add_argument("--title", default=None,
                      help="title to put in the config file")
    init.add_argument("--force", action="store_true",
                      help="overwrite existing starter files")
    init.set_defaults(handler=command_init)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "handler"):
        parser.print_help()
        return 2
    try:
        return args.handler(args)
    except ExplainerError as error:
        print("Error: %s" % error, file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 1


if __name__ == "__main__":
    sys.exit(main())
