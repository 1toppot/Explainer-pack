"""Tests for Explainer Pack. Run with: python3 -m unittest discover -s tests

Note on non-English fixtures: the Bengali danda is written as the escape
sequence \\u0964 so this file stays plain ASCII, matching the rest of the
repository. At runtime the splitter receives the real character.
"""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from explainer_pack import cli  # noqa: E402
from explainer_pack.core import (  # noqa: E402
    ExplainerError,
    build_cues,
    build_pack,
    check_script,
    format_clock,
    format_timestamp,
    parse_script,
    render_chapters,
    render_srt,
    render_thumbnail,
    render_vtt,
    split_sentences,
    title_options,
    validate_wpm,
    visual_suggestions,
    wrap_subtitle,
)

SAMPLE = """# Why Discounts Work

## The hook

Have you ever bought something just because it was 40 percent off? Your
brain was doing its job.

## The trick

A crossed-out price becomes an anchor. The lower number feels like a
win, even when it is not.

## The takeaway

A sale only saves money when you needed the thing first.
"""


class SentenceSplitterTests(unittest.TestCase):
    def test_english_periods_split(self):
        self.assertEqual(
            split_sentences("Hello world. This is English! Does it split? Yes."),
            ["Hello world.", "This is English!", "Does it split?", "Yes."])

    def test_abbreviations_do_not_split(self):
        result = split_sentences(
            "Dr. Smith met Mr. Jones in the U.S. capital. They talked, "
            "e.g. about prices, i.e. about money.")
        self.assertEqual(len(result), 2)
        self.assertTrue(result[0].startswith("Dr. Smith"))

    def test_decimal_does_not_split(self):
        result = split_sentences("It takes 3.5 seconds. That is fast.")
        self.assertEqual(result, ["It takes 3.5 seconds.", "That is fast."])

    def test_ellipsis_pause_and_end(self):
        self.assertEqual(
            split_sentences("Wait... what happened? Nobody knows."),
            ["Wait... what happened?", "Nobody knows."])
        self.assertEqual(
            split_sentences("And then it stopped... Silence followed."),
            ["And then it stopped...", "Silence followed."])

    def test_initials_and_quotes(self):
        result = split_sentences(
            'J. R. R. Tolkien wrote books. She said "Stop now." Then left.')
        self.assertEqual(len(result), 3)
        self.assertTrue(result[0].startswith("J. R. R. Tolkien"))

    def test_bengali_danda_splits(self):
        # Three sentences separated by the danda (U+0964), written with
        # escapes so this file stays ASCII.
        text = ("first sentence\u0964 second sentence\u0964 "
                "third sentence\u0964")
        result = split_sentences(text)
        self.assertEqual(len(result), 3)
        self.assertTrue(result[0].endswith("\u0964"))

    def test_no_terminator_still_one_sentence(self):
        self.assertEqual(split_sentences("just some words"),
                         ["just some words"])
        self.assertEqual(split_sentences("   "), [])


    def test_danda_without_space_and_lowercase_start(self):
        self.assertEqual(
            split_sentences("First one\u0964Second one\u0964 Third."),
            ["First one\u0964", "Second one\u0964", "Third."])
        self.assertEqual(
            split_sentences("Hello. then she left. Dr. Smith stayed."),
            ["Hello.", "then she left.", "Dr. Smith stayed."])


class ParseScriptTests(unittest.TestCase):
    def test_headings_become_scenes_not_narration(self):
        script = parse_script(SAMPLE)
        self.assertEqual(script.document_title, "Why Discounts Work")
        self.assertEqual([scene.title for scene in script.scenes],
                         ["The hook", "The trick", "The takeaway"])
        narration = " ".join(script.sentences)
        self.assertNotIn("The hook", narration)
        self.assertNotIn("#", narration)

    def test_paragraphs_become_scenes_without_headings(self):
        script = parse_script("First paragraph here. Still first.\n\n"
                              "Second paragraph starts. It continues.")
        self.assertEqual(len(script.scenes), 2)
        self.assertEqual(script.scenes[0].title, "Opening")

    def test_markdown_decoration_is_stripped(self):
        script = parse_script(
            "This is **bold** and [a link](https://example.com) here.\n")
        self.assertEqual(
            script.sentences,
            ["This is bold and a link here."])


    def test_front_matter_and_notes_are_not_narration(self):
        script = parse_script(
            "---\ntitle: Draft\n---\n# Real Title\n\n"
            "Hello world. More here.\n\n<!-- smile at camera -->\n\n"
            "| A | B |\n|---|---|\n\n![chart](chart.png)\n\n"
            "~~~\nnot narration\n~~~\n\nLast words here.")
        self.assertEqual(script.document_title, "Real Title")
        narration = " ".join(script.sentences)
        for junk in ("Draft", "smile", "chart", "not narration", "|"):
            self.assertNotIn(junk, narration)


class TimingAndSubtitleTests(unittest.TestCase):
    def test_timestamp_formats(self):
        self.assertEqual(format_timestamp(3661.5, ","), "01:01:01,500")
        self.assertEqual(format_timestamp(61.25, "."), "00:01:01.250")
        self.assertEqual(format_clock(0), "00:00")
        self.assertEqual(format_clock(3725), "1:02:05")

    def test_wrapping_limits(self):
        text = ("This is a fairly long subtitle sentence that keeps "
                "going well past one line of text on screen")
        lines = wrap_subtitle(text)
        for line in lines:
            self.assertLessEqual(len(line), 42)
        # Wrapping must never silently drop words.
        self.assertEqual(" ".join(lines), text)

    def test_cue_chunks_never_lose_words(self):
        # 30 + 30 + 20 characters fit the old 84-char budget but wrap
        # to three lines; the third word used to vanish from the SRT.
        sentence = " ".join(["a" * 30, "b" * 30, "c" * 20]) + "."
        script = parse_script(sentence)
        cues = build_cues(script, 150)
        self.assertEqual(" ".join(cue.text for cue in cues), sentence)
        for cue in cues:
            self.assertLessEqual(len(wrap_subtitle(cue.text)), 2)
        self.assertIn("c" * 20, render_srt(cues))

    def test_vtt_escapes_markup(self):
        script = parse_script("Use <b>bold</b> & arrows --> here. Next.")
        vtt = render_vtt(build_cues(script, 150))
        # Inline HTML is stripped at parse time; the remaining &, <, >
        # characters are escaped so they cannot become VTT markup.
        self.assertNotIn("<b>", vtt)
        self.assertIn("bold &amp; arrows", vtt)
        self.assertIn("&amp;", vtt)
        self.assertNotIn("<b>", vtt)

    def test_srt_and_vtt_structure(self):
        script = parse_script(SAMPLE)
        cues = build_cues(script, 150)
        srt = render_srt(cues)
        vtt = render_vtt(cues)
        self.assertIn("00:00:00,000 --> ", srt)
        self.assertTrue(vtt.startswith("WEBVTT\n"))
        self.assertIn("00:00:00.000 --> ", vtt)
        for cue in cues:
            self.assertLess(cue.start, cue.end)
            for line in wrap_subtitle(cue.text):
                self.assertLessEqual(len(line), 42)

    def test_long_sentence_splits_into_cues(self):
        long_sentence = " ".join(["word"] * 60) + "."
        script = parse_script(long_sentence)
        cues = build_cues(script, 150)
        self.assertGreater(len(cues), 2)
        for cue in cues:
            self.assertLessEqual(len(cue.text), 84)

    def test_chapters_start_at_zero(self):
        script = parse_script(SAMPLE)
        from explainer_pack.core import assign_timing
        assign_timing(script, 150)
        chapters = render_chapters(script)
        self.assertTrue(chapters.startswith("00:00 The hook"))
        # YouTube ignores chapters under 10 seconds apart, so the
        # short middle scene merges into the opening chapter.
        self.assertNotIn("The trick", chapters)
        self.assertIn("The takeaway", chapters)


class OutputTests(unittest.TestCase):
    def test_storyboard_escapes_pipes_and_varies_visuals(self):
        script = parse_script(
            "## Prices\n\nThe price is 10 dollars | a bargain for money.\n\n"
            "## Memory\n\nYour brain and memory decide what you remember.\n\n"
            "## History\n\nOne hundred years ago the city looked different.\n")
        outputs = build_pack(script, title="Test | Title", wpm=150)
        storyboard = outputs["storyboard.md"]
        self.assertIn("\\|", storyboard)
        suggestions = visual_suggestions(script)
        self.assertEqual(len(set(suggestions)), len(suggestions))

    def test_thumbnail_escapes_and_wraps_long_title(self):
        title = ("The Extremely Long and Detailed Story of How a Tiny "
                 "Price Tag <script> & Friends Changed Everything")
        svg = render_thumbnail(title, hook="A hook & more")
        self.assertIn('width="1280" height="720"', svg)
        self.assertIn("&lt;script&gt;", svg)
        self.assertIn("&amp;", svg)
        self.assertNotIn("<script>", svg)
        text_lines = [line for line in svg.splitlines()
                      if 'font-weight="bold" fill="#ffffff"' in line]
        self.assertGreaterEqual(len(text_lines), 2)
        self.assertLessEqual(len(text_lines), 4)

    def test_thumbnail_marks_truncation(self):
        svg = render_thumbnail("x" * 300, hook=" ".join(["word"] * 40),
                               channel="A Very Long Channel Name Here")
        self.assertIn("...", svg)
        self.assertNotIn("A VERY LONG CHANNEL NAME H", svg)

    def test_vertical_thumbnail_dimensions(self):
        svg = render_thumbnail("Short Title", width=1080, height=1920)
        self.assertIn('width="1080" height="1920"', svg)

    def test_three_distinct_title_options_without_hook(self):
        script = parse_script(SAMPLE)
        options = title_options("Why Discounts Work", "", script)
        self.assertEqual(len(options), 3)
        self.assertEqual(len({option.lower() for option in options}), 3)

    def test_manifest_is_machine_readable(self):
        script = parse_script(SAMPLE)
        outputs = build_pack(script, title="Why Discounts Work", wpm=150,
                             source_name="script.md")
        manifest = json.loads(outputs["manifest.json"])
        self.assertEqual(manifest["scene_count"], 3)
        self.assertEqual(manifest["title"], "Why Discounts Work")
        self.assertEqual(set(manifest["outputs"]), set(outputs.keys()))
        self.assertGreater(manifest["estimated_duration_seconds"], 0)

    def test_build_is_deterministic(self):
        first = build_pack(parse_script(SAMPLE), title="T", wpm=150)
        second = build_pack(parse_script(SAMPLE), title="T", wpm=150)
        self.assertEqual(first, second)


class CheckTests(unittest.TestCase):
    def test_hook_and_pacing_warnings(self):
        dull = parse_script(
            "This video is about a topic. The topic has some parts. "
            + " ".join(["filler"] * 40) + ".")
        report = check_script(dull, 150)
        self.assertFalse(report["has_hook"])
        self.assertTrue(any("hook" in warning.lower()
                            for warning in report["warnings"]))
        self.assertTrue(any("25 words" in warning
                            for warning in report["warnings"]))

    def test_good_script_has_hook(self):
        report = check_script(parse_script(SAMPLE), 150)
        self.assertTrue(report["has_hook"])
        self.assertGreater(report["duration_seconds"], 0)

    def test_wpm_validation(self):
        self.assertEqual(validate_wpm(150), 150.0)
        for bad in (0, -10, 10000, "fast", None):
            with self.assertRaises(ExplainerError):
                validate_wpm(bad)


class CliTests(unittest.TestCase):
    def run_cli(self, argv):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_build_end_to_end_in_temp_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            script_file = Path(tmp) / "my-script.md"
            script_file.write_text(SAMPLE, encoding="utf-8")
            out_dir = Path(tmp) / "out"
            code, stdout, _stderr = self.run_cli(
                ["build", str(script_file), "--out", str(out_dir)])
            self.assertEqual(code, 0)
            self.assertIn("Built explainer pack", stdout)
            expected = {
                "storyboard.md", "subtitles.srt", "subtitles.vtt",
                "chapters.txt", "thumbnail.svg", "thumbnail-vertical.svg",
                "upload-pack.md", "teleprompter.txt", "manifest.json",
            }
            self.assertEqual(
                {path.name for path in out_dir.iterdir()}, expected)
            manifest = json.loads(
                (out_dir / "manifest.json").read_text(encoding="utf-8"))
            # Title derived from the first heading, no --title needed.
            self.assertEqual(manifest["title"], "Why Discounts Work")

    def test_missing_file_is_friendly_error(self):
        code, _stdout, stderr = self.run_cli(
            ["build", "no-such-script-xyz.md"])
        self.assertNotEqual(code, 0)
        self.assertIn("not found", stderr)
        self.assertNotIn("Traceback", stderr)

    def test_empty_script_is_friendly_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty.md"
            empty.write_text("# Only a heading\n", encoding="utf-8")
            code, _stdout, stderr = self.run_cli(["check", str(empty)])
            self.assertNotEqual(code, 0)
            self.assertIn("No narration", stderr)
            self.assertNotIn("Traceback", stderr)

    def test_bad_wpm_is_friendly_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            script_file = Path(tmp) / "script.md"
            script_file.write_text(SAMPLE, encoding="utf-8")
            for bad in ("0", "-5", "fast"):
                code, _stdout, stderr = self.run_cli(
                    ["check", str(script_file), "--wpm", bad])
                self.assertNotEqual(code, 0)
                self.assertIn("Words per minute", stderr)
                self.assertNotIn("Traceback", stderr)

    def test_init_scaffolds_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "starter"
            code, stdout, _stderr = self.run_cli(["init", str(target)])
            self.assertEqual(code, 0)
            self.assertTrue((target / "script.md").is_file())
            self.assertTrue((target / "explainer-pack.json").is_file())
            self.assertIn("Next steps", stdout)
            code, _stdout, stderr = self.run_cli(["init", str(target)])
            self.assertNotEqual(code, 0)
            self.assertIn("Refusing to overwrite", stderr)
            code, _stdout, _stderr = self.run_cli(
                ["init", str(target), "--force"])
            self.assertEqual(code, 0)

    def test_bad_config_types_are_friendly_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            script_file = Path(tmp) / "script.md"
            script_file.write_text(SAMPLE, encoding="utf-8")
            config_file = Path(tmp) / "explainer-pack.json"
            for payload in ('{"title": ["x"]}', '{"tags": "psychology"}',
                            '{"channel": 7}'):
                config_file.write_text(payload, encoding="utf-8")
                code, _stdout, stderr = self.run_cli(
                    ["build", str(script_file), "--config",
                     str(config_file), "--out", str(Path(tmp) / "out")])
                self.assertNotEqual(code, 0)
                self.assertIn("Config option", stderr)
                self.assertNotIn("Traceback", stderr)

    def test_init_title_matches_script_heading(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "starter"
            code, _stdout, _stderr = self.run_cli(
                ["init", str(target), "--title", "My Custom Title"])
            self.assertEqual(code, 0)
            self.assertTrue((target / "script.md").read_text(
                encoding="utf-8").startswith("# My Custom Title"))
            config = json.loads((target / "explainer-pack.json").read_text(
                encoding="utf-8"))
            self.assertEqual(config["channel"], "")

    def test_check_command_reports_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            script_file = Path(tmp) / "script.md"
            script_file.write_text(SAMPLE, encoding="utf-8")
            code, stdout, _stderr = self.run_cli(
                ["check", str(script_file), "--wpm", "120"])
            self.assertEqual(code, 0)
            self.assertIn("Estimated runtime", stdout)
            self.assertIn("120 words per minute", stdout)


class AuditCycle2Tests(unittest.TestCase):
    def test_abbreviation_at_sentence_end_splits_before_pronoun(self):
        self.assertEqual(
            split_sentences("He moved to the U.S. He liked it."),
            ["He moved to the U.S.", "He liked it."])
        self.assertEqual(
            split_sentences("She works at Acme Inc. She likes it."),
            ["She works at Acme Inc.", "She likes it."])
        # A noun after the abbreviation is a continuation, not a split.
        self.assertEqual(
            len(split_sentences(
                "Dr. Smith met Mr. Jones in the U.S. capital. "
                "They talked.")), 2)

    def test_month_abbreviations_do_not_split(self):
        self.assertEqual(
            split_sentences("On Jan. 5, 2024 it rained. Hard."),
            ["On Jan. 5, 2024 it rained.", "Hard."])

    def test_setext_headings_become_title_and_scenes(self):
        script = parse_script(
            "My Title\n========\n\nHello world this is narration.\n\n"
            "Section Two\n-----------\n\nMore narration here today.\n")
        self.assertEqual(script.document_title, "My Title")
        self.assertEqual([scene.title for scene in script.scenes],
                         ["Opening", "Section Two"])
        self.assertNotIn("========", " ".join(script.sentences))

    def test_snake_case_and_link_with_parentheses_survive_cleanup(self):
        script = parse_script(
            "The snake_case_word stays. See [the guide]"
            "(https://example.com/a_(b)) for details.\n")
        text = " ".join(script.sentences)
        self.assertIn("snake_case_word", text)
        self.assertIn("the guide for details", text)
        self.assertNotIn(")", text)

    def test_check_warns_below_three_chapters(self):
        script = parse_script(
            "# T\n\n## A\n" + "word " * 10 + ".\n\n## B\n"
            + "word " * 10 + ".\n")
        report = check_script(script, 150)
        self.assertLess(report["chapter_count"], 3)
        self.assertTrue(any("at least 3 chapters" in warning
                            for warning in report["warnings"]))

    def test_check_warns_about_fast_subtitle_cues(self):
        script = parse_script(
            "# T\n\n" + "supercalifragilisticexpialidocious " * 10
            + ".\n")
        report = check_script(script, 400)
        self.assertGreater(report["fastest_cue_chars_per_second"], 21)
        self.assertTrue(any("characters" in warning
                            and "per second" in warning
                            for warning in report["warnings"]))

    def test_whitespace_title_falls_back_and_newlines_collapse(self):
        with tempfile.TemporaryDirectory() as folder:
            script_file = Path(folder) / "my-video.md"
            script_file.write_text(SAMPLE, encoding="utf-8")
            out = Path(folder) / "out"
            with redirect_stdout(io.StringIO()):
                code = cli.main(["build", str(script_file),
                                 "--title", "   ", "--out", str(out)])
            self.assertEqual(code, 0)
            pack = (out / "upload-pack.md").read_text(encoding="utf-8")
            self.assertIn("# YouTube Upload Pack: Why Discounts Work",
                          pack)
            with redirect_stdout(io.StringIO()):
                code = cli.main(["build", str(script_file),
                                 "--title", "Line one\n## Injected",
                                 "--out", str(out)])
            self.assertEqual(code, 0)
            pack = (out / "upload-pack.md").read_text(encoding="utf-8")
            self.assertIn("Line one ## Injected", pack)
            self.assertNotIn("\n## Injected\n", pack)

    def test_config_bom_and_unknown_option_warning(self):
        with tempfile.TemporaryDirectory() as folder:
            script_file = Path(folder) / "script.md"
            script_file.write_text(SAMPLE, encoding="utf-8")
            config_file = Path(folder) / "explainer-pack.json"
            config_file.write_bytes(
                b"\xef\xbb\xbf" + b'{"titel": "Typo", "wpm": 150}')
            stderr = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(stderr):
                code = cli.main(["check", str(script_file)])
            self.assertEqual(code, 0)
            self.assertIn("unknown config option", stderr.getvalue())
            self.assertIn("titel", stderr.getvalue())

    def test_blocked_output_name_writes_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            script_file = Path(folder) / "script.md"
            script_file.write_text(SAMPLE, encoding="utf-8")
            out = Path(folder) / "out"
            (out / "manifest.json").mkdir(parents=True)
            with redirect_stdout(io.StringIO()), \
                    redirect_stderr(io.StringIO()):
                code = cli.main(["build", str(script_file),
                                 "--out", str(out)])
            self.assertEqual(code, 1)
            # No partial pack: only the blocking folder exists.
            self.assertEqual([path.name for path in out.iterdir()],
                             ["manifest.json"])

    def test_tags_are_sanitized_for_youtube(self):
        from explainer_pack.core import suggest_tags
        script = parse_script("# T\n\n## A\nHello world today.\n")
        tags = suggest_tags("T", script,
                            extra_tags=["a,b", "<script>", "money"])
        self.assertTrue(all("," not in tag and "<" not in tag
                            and ">" not in tag for tag in tags))
        self.assertNotIn("a", tags)


    def test_imperative_after_abbreviation_splits(self):
        self.assertEqual(
            split_sentences("Meet at 3 p.m. Do not be late."),
            ["Meet at 3 p.m.", "Do not be late."])
        self.assertEqual(
            split_sentences(
                "The shop closes at 9 p.m. Bring your receipt."),
            ["The shop closes at 9 p.m.", "Bring your receipt."])
        # A surname after a person title is not an imperative.
        self.assertEqual(
            split_sentences("Dr. Bring called. He left."),
            ["Dr. Bring called.", "He left."])
        # A noun continuation still does not split.
        self.assertEqual(
            len(split_sentences("The U.S. Congress met today.")), 1)

    def test_tables_and_unclosed_fence_warn_instead_of_silent_loss(self):
        table = parse_script(
            "# T\n\n## S\n\nHello world.\n\nName | Price\n"
            "--- | ---\nApple | 3\n\nAfter table.\n")
        text = " ".join(table.sentences)
        self.assertIn("After table.", text)
        self.assertNotIn("Apple", text)
        self.assertTrue(any("table" in warning
                            for warning in table.warnings))
        report = check_script(table, 150)
        self.assertTrue(any("table" in warning
                            for warning in report["warnings"]))
        unclosed = parse_script(
            "# T\n\n## S\n\nHello world.\n\n```\ncode\n\n"
            "Lost narration here.\n")
        self.assertNotIn("Lost", " ".join(unclosed.sentences))
        self.assertTrue(any("never closed" in warning
                            for warning in unclosed.warnings))

    def test_reference_links_footnotes_and_html_are_not_narration(self):
        script = parse_script(
            "# T\n\n## S\n\nRead [the guide][1] today.[^1] "
            "See <https://example.com> now, <b>please</b>.\n\n"
            "[1]: https://example.com/guide\n[^1]: Source note.\n")
        text = " ".join(script.sentences)
        self.assertIn("Read the guide today.", text)
        self.assertIn("See now, please.", text)
        self.assertNotIn("example.com", text)
        self.assertNotIn("Source note", text)

    def test_tags_include_generic_discovery_tags(self):
        from explainer_pack.core import suggest_tags
        script = parse_script(
            "# Why Timers Work\n\n## The hook\n\n"
            "Why does a countdown timer hurry you? The timer and the "
            "price and the shop all push the same button in your "
            "brain, again and again, every single day of the week.\n")
        tags = suggest_tags("Why Timers Work", script)
        self.assertIn("explainer", tags)
        self.assertNotIn("the hook", tags)


if __name__ == "__main__":
    unittest.main()
