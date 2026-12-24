"""Core engine for Explainer Pack.

Everything here uses only the Python standard library. The functions are
deterministic: the same script and options always produce the same output,
which makes the generated files easy to diff, test, and commit.

The tool is written in English, but it can process scripts in other
languages. Sentence splitting understands the Bengali danda (U+0964) and
double danda (U+0965) in addition to English punctuation, so a script does
not need English full stops to be split into scenes and subtitle cues.
"""

from __future__ import annotations

import json
import math
import re
import textwrap
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

__version__ = "1.0.0"

DANDA = "\u0964"
DOUBLE_DANDA = "\u0965"
ELLIPSIS = "\u2026"

# Words whose trailing period does not end a sentence in normal prose.
ABBREVIATIONS = {
    "approx", "appt", "apt", "assn", "bros", "capt", "co", "col", "corp",
    "dept", "dr", "ed", "e.g", "est", "etc", "fig", "figs", "gen", "gov",
    "hon", "i.e", "inc", "jr", "lt", "ltd", "max", "min", "mr", "mrs",
    "ms", "no", "nos", "p.m", "a.m", "pp", "prof", "rep", "rev", "sen",
    "sgt", "sr", "st", "u.k", "u.s", "u.s.a", "univ", "vol", "vs",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept",
    "oct", "nov", "dec", "al", "viz", "cf", "ca", "ph.d", "m.d",
    "b.c", "a.d", "dist", "mt", "ft",
}

STOPWORDS = {
    "a", "about", "above", "after", "again", "all", "also", "am", "an",
    "and", "any", "are", "as", "at", "be", "because", "been", "before",
    "being", "below", "between", "but", "by", "can", "could", "did", "do",
    "does", "doing", "down", "during", "each", "few", "for", "from",
    "further", "had", "has", "have", "having", "he", "her", "here", "hers",
    "him", "his", "how", "i", "if", "in", "into", "is", "it", "its",
    "just", "me", "more", "most", "my", "no", "nor", "not", "now", "of",
    "off", "on", "once", "only", "or", "other", "our", "out", "over",
    "own", "same", "she", "should", "so", "some", "such", "than", "that",
    "the", "their", "them", "then", "there", "these", "they", "this",
    "those", "through", "to", "too", "under", "until", "up", "very",
    "was", "we", "were", "what", "when", "where", "which", "while", "who",
    "why", "will", "with", "you", "your", "says", "said", "even",
    "feels", "feel", "one", "two", "three", "get", "gets", "make",
    "makes", "way", "thing", "things", "really", "much", "many",
}

HOOK_WORDS = {
    "secret", "hidden", "never", "stop", "imagine", "why", "how", "what",
    "mistake", "truth", "nobody", "everyone", "wrong", "surprising",
    "actually", "before", "warning", "free", "money", "you",
}

WORD_RE = re.compile(r"[^\W_]+(?:['\u2019-][^\W_]+)*", re.UNICODE)
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LINK_RE = re.compile(r"!?\[([^\]]{0,300})\]\((?:[^()]|\([^()]*\)){0,600}\)")
LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


class ExplainerError(Exception):
    """A user-facing error. The CLI prints it without a traceback."""


@dataclass
class Scene:
    """One storyboard scene: a heading section, or one paragraph."""

    title: str
    sentences: list = field(default_factory=list)
    start: float = 0.0
    end: float = 0.0

    @property
    def words(self) -> int:
        return sum(count_words(sentence) for sentence in self.sentences)

    @property
    def narration(self) -> str:
        return " ".join(self.sentences)


@dataclass
class Script:
    """A parsed script: an optional document title plus ordered scenes."""

    scenes: list = field(default_factory=list)
    document_title: str = ""
    # Non-fatal parse notes (dropped tables, unclosed code fence) so
    # content is never lost silently; the CLI surfaces these.
    warnings: list = field(default_factory=list)

    @property
    def sentences(self) -> list:
        result = []
        for scene in self.scenes:
            result.extend(scene.sentences)
        return result

    @property
    def words(self) -> int:
        return sum(scene.words for scene in self.scenes)


@dataclass
class Cue:
    """One subtitle cue."""

    start: float
    end: float
    text: str


def count_words(text: str) -> int:
    """Count spoken words. Numbers count as words; punctuation does not."""
    return len(WORD_RE.findall(text))


def clean_markdown_line(line: str) -> str:
    """Strip Markdown decoration that should never be read aloud."""
    line = re.sub(r"!\[[^\]]{0,300}\]\((?:[^()]|\([^()]*\)){0,600}\)",
                  "", line)  # Images: not narration.
    line = re.sub(r"!\[[^\]]{0,300}\]\[[^\]]{0,100}\]", "", line)
    line = LINK_RE.sub(r"\1", line)
    # Reference-style links keep their text; footnote markers,
    # autolinks, and inline HTML tags are never read aloud.
    line = re.sub(r"\[([^\]]{1,300})\]\[[^\]]{0,100}\]", r"\1", line)
    line = re.sub(r"\[\^[^\]]{1,50}\]", "", line)
    line = re.sub(r"<(?:https?://|mailto:)[^>\s]+>", "", line)
    line = re.sub(r"</?[A-Za-z][^>]{0,200}>", "", line)
    line = re.sub(r"`([^`]*)`", r"\1", line)
    line = re.sub(r"\*\*(.*?)\*\*", r"\1", line)
    # Underscore emphasis needs word boundaries, so identifiers such
    # as snake_case_word are not mangled into "snakecaseword".
    line = re.sub(r"(?<![A-Za-z0-9])__(.*?)__(?![A-Za-z0-9])", r"\1", line)
    line = re.sub(r"\*(.*?)\*", r"\1", line)
    line = re.sub(r"(?<![A-Za-z0-9])_(.*?)_(?![A-Za-z0-9])", r"\1", line)
    line = re.sub(r"~~(.*?)~~", r"\1", line)
    line = re.sub(r"^\s*>\s?", "", line)
    line = LIST_RE.sub("", line)
    return line.strip()


def _is_abbreviation(text: str, dot_index: int) -> bool:
    """Return True when the period at dot_index belongs to an abbreviation."""
    start = dot_index
    while start > 0 and (text[start - 1].isalnum() or text[start - 1] == "."):
        start -= 1
    token = text[start:dot_index].lower()
    if token in ABBREVIATIONS:
        rest = text[dot_index + 1:].lstrip()
        # "etc." followed by a capital usually does end the sentence.
        if token == "etc":
            return not (rest and rest[0].isupper())
        # An abbreviation can still end a sentence: "He moved to the
        # U.S. He liked it." A capital pronoun or demonstrative after
        # the period is a new sentence subject, not a continuation
        # ("the U.S. Congress" and "Acme Inc. CEO" stay together
        # because a noun follows). Month abbreviations before a day
        # number ("Jan. 5") never split.
        following = re.match(r"[A-Za-z]+", rest)
        if following and following.group(0) in {
                "He", "She", "It", "They", "We", "I", "You",
                "This", "That", "There", "Then"}:
            return False
        # An imperative can also start the next sentence: "Meet at
        # 3 p.m. Do not be late." Person titles are excluded because
        # a surname can follow them ("Dr. Bring called"), and month
        # abbreviations because a day number or month name follows.
        person_titles = {"dr", "mr", "mrs", "ms", "prof", "sen", "rep",
                         "rev", "hon", "gen", "col", "capt", "lt", "sgt"}
        months = {"jan", "feb", "mar", "apr", "jun", "jul", "aug",
                  "sep", "sept", "oct", "nov", "dec"}
        imperatives = {
            "Do", "Bring", "Call", "Check", "Remember", "Note",
            "Please", "Come", "Go", "Take", "Send", "Ask", "Look",
            "Watch", "Stop", "Start", "Keep", "Make", "Try", "Use",
            "Read", "Write", "Tell", "Show", "Give", "Find", "Leave",
            "Stay", "Wait", "Listen", "Think", "Imagine", "Consider",
            "Avoid", "Never", "Always", "Turn", "Open", "Close",
            "Press", "Click", "Save", "Book", "Order", "Pay",
        }
        if following and token not in person_titles \
                and token not in months \
                and following.group(0) in imperatives:
            return False
        return True
    # A single capital letter is an initial: "J. R. R. Tolkien".
    if len(token) == 1 and text[start].isupper():
        return True
    return False


def split_sentences(text: str) -> list:
    """Split one paragraph of narration into sentences.

    Handles English periods, question and exclamation marks, ellipses,
    decimals such as 3.5, abbreviations such as Dr. and e.g., initials,
    closing quotes and brackets, and the Bengali danda. A period only ends
    a sentence when what follows looks like a new sentence, so
    "example.com is a site." stays in one piece.
    """
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    sentences = []
    start = 0
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        end = None
        if char in (DANDA, DOUBLE_DANDA):
            end = index + 1
        elif char in "?!":
            end = index + 1
            # Absorb runs such as "?!" or "!!" into one terminator.
            while end < length and text[end] in "?!":
                end += 1
        elif char == ELLIPSIS:
            end = index + 1
        elif char == ".":
            if text[index:index + 3] == "...":
                end = index + 3
                # An ellipsis before a lowercase word is a pause, not an end.
                rest = text[end:].lstrip()
                if rest and rest[0].islower():
                    index = end
                    continue
            elif index > 0 and index + 1 < length \
                    and text[index - 1].isdigit() and text[index + 1].isdigit():
                index += 1
                continue  # A decimal point, as in 3.5.
            elif _is_abbreviation(text, index):
                index += 1
                continue
            else:
                end = index + 1
        if end is None:
            index += 1
            continue
        # Absorb closing quotes and brackets into the sentence.
        while end < length and text[end] in "\"'\u201d\u2019)]}":
            end += 1
        rest = text[end:]
        if rest.strip() == "":
            sentences.append(text[start:end].strip())
            start = length
            break
        if not rest[0].isspace():
            if char in (DANDA, DOUBLE_DANDA):
                # Bengali text often has no space after a danda.
                sentences.append(text[start:end].strip())
                start = end
                index = end
                continue
            index = end
            continue  # No space after the mark: not a sentence boundary.
        following = rest.lstrip()
        if char in (DANDA, DOUBLE_DANDA):
            boundary = True  # Bengali has no capital letters to check.
        elif char in "?!":
            boundary = True
        else:
            first = following[0]
            # Abbreviations, initials, and decimals were handled above,
            # so a lowercase word here is an informal sentence start.
            boundary = first.isalpha() or first.isdigit() \
                or first in "\"'\u201c\u2018([{"
        if boundary:
            sentences.append(text[start:end].strip())
            start = end + (len(rest) - len(following))
            index = start
        else:
            index = end
    tail = text[start:].strip()
    if tail:
        sentences.append(tail)
    return [sentence for sentence in sentences if sentence]


def parse_script(text: str) -> Script:
    """Parse a plain-text or Markdown script into scenes.

    A leading level-1 heading becomes the document title. Every other
    heading starts a new scene and becomes its title (headings are never
    treated as narration, so they never appear in subtitles). Without
    headings, each paragraph becomes a scene.
    """
    # YAML front matter is metadata, not narration. Strip it so the
    # level-1 heading after it is still recognised as the title.
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for closing in range(1, len(lines)):
            if lines[closing].strip() in ("---", "..."):
                text = "\n".join(lines[closing + 1:])
                break
    # HTML comments are production notes, never narration.
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    script = Script()
    if "<!--" in text:
        text = text.split("<!--", 1)[0]
        script.warnings.append(
            "An HTML comment was never closed, so everything after "
            "it was treated as a production note, not narration.")
    current = None
    current_is_heading = False
    paragraph_lines = []
    fence_marker = None  # The opening ``` or ~~~ run, while inside one.
    in_table = False
    table_warned = False
    seen_content = False

    def warn_table_dropped():
        nonlocal table_warned
        if not table_warned:
            table_warned = True
            script.warnings.append(
                "Markdown table rows were treated as production "
                "notes, not narration. If a table is meant to be "
                "spoken, write it as sentences instead.")

    def flush_paragraph():
        nonlocal current, seen_content
        if not paragraph_lines:
            return
        paragraph = " ".join(paragraph_lines)
        paragraph_lines.clear()
        sentences = split_sentences(paragraph)
        if not sentences:
            return
        seen_content = True
        if current is None:
            title = "Opening" if not script.scenes else \
                "Scene %d" % (len(script.scenes) + 1)
            current = Scene(title=title)
            script.scenes.append(current)
        current.sentences.extend(sentences)

    for raw_line in text.splitlines():
        line = raw_line.strip()
        fence = re.match(r"(`{3,}|~{3,})(.*)$", line)
        if fence_marker is not None:
            # Only a fence of the same character, at least as long,
            # with no info string closes the block.
            if fence and fence.group(1)[0] == fence_marker[0] \
                    and len(fence.group(1)) >= len(fence_marker) \
                    and not fence.group(2).strip():
                fence_marker = None
            continue
        if fence:
            flush_paragraph()
            fence_marker = fence.group(1)
            continue
        # Setext headings: a paragraph underlined with === (level 1)
        # or --- (level 2). Without this the underline was read aloud
        # as narration ("My Title ========").
        if paragraph_lines and re.fullmatch(r"=+|-+", line):
            level = 1 if line.startswith("=") else 2
            title = clean_markdown_line(" ".join(paragraph_lines))
            paragraph_lines.clear()
            if level == 1 and not seen_content and not script.scenes \
                    and not script.document_title:
                script.document_title = title
                continue
            current = Scene(
                title=title or "Scene %d" % (len(script.scenes) + 1))
            current_is_heading = True
            script.scenes.append(current)
            seen_content = True
            continue
        if re.fullmatch(r"#{1,6}", line):
            flush_paragraph()
            continue  # A bare "#" line is an empty heading, not narration.
        heading = HEADING_RE.match(line)
        if heading:
            flush_paragraph()
            level = len(heading.group(1))
            title = clean_markdown_line(heading.group(2))
            if level == 1 and not seen_content and not script.scenes \
                    and not script.document_title:
                script.document_title = title
                continue
            current = Scene(title=title or "Scene %d" % (len(script.scenes) + 1))
            current_is_heading = True
            script.scenes.append(current)
            seen_content = True
            continue
        if not line:
            in_table = False
            flush_paragraph()
            # A blank line ends a paragraph. In a script without headings
            # the next paragraph is a new scene; under a heading it is not.
            if current is not None and not current_is_heading:
                current = None
            continue
        if re.fullmatch(r"\[[^\]]{1,100}\]:\s*\S+.*", line):
            continue  # A link or footnote definition, not narration.
        if "|" in line and "---" in line \
                and re.fullmatch(r"\|?[\s:|-]+\|?", line):
            # Table separator row, with or without leading pipes. The
            # header row above it is table content too, not narration.
            if paragraph_lines and "|" in paragraph_lines[-1]:
                paragraph_lines.pop()
            flush_paragraph()
            in_table = True
            warn_table_dropped()
            continue
        if line.startswith("|") or (in_table and "|" in line):
            in_table = True
            warn_table_dropped()
            continue  # A Markdown table row is not narration.
        if re.fullmatch(r"([-*_]\s*){3,}", line):
            flush_paragraph()
            continue  # A horizontal rule is decoration, not narration.
        cleaned = clean_markdown_line(line)
        if cleaned:
            paragraph_lines.append(cleaned)
    flush_paragraph()
    if fence_marker is not None:
        script.warnings.append(
            "A code fence was never closed, so everything after it "
            "was treated as a production note, not narration. Add "
            "the closing fence if that text is meant to be spoken.")
    # Drop heading-only scenes that never received narration.
    script.scenes = [scene for scene in script.scenes if scene.sentences]
    for number, scene in enumerate(script.scenes, start=1):
        if scene.title.startswith("Scene ") or scene.title == "Opening":
            if len(script.scenes) == 1:
                scene.title = "Opening"
            elif scene.title != "Opening":
                scene.title = "Scene %d" % number
    return script


def validate_wpm(wpm) -> float:
    """Validate a words-per-minute value, with a friendly error."""
    if isinstance(wpm, bool):
        raise ExplainerError(
            "Words per minute must be a number, got %r." % (wpm,))
    try:
        value = float(wpm)
    except (TypeError, ValueError):
        raise ExplainerError(
            "Words per minute must be a number, got %r." % (wpm,))
    if not math.isfinite(value) or value < 40 or value > 400:
        raise ExplainerError(
            "Words per minute must be between 40 and 400, got %s. "
            "Most narration sits between 130 and 170." % _trim_number(value))
    return value


def _trim_number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def sentence_duration(sentence: str, wpm: float) -> float:
    """Estimated seconds to say one sentence, with a one-second floor."""
    return max(1.0, count_words(sentence) * 60.0 / wpm)


def assign_timing(script: Script, wpm: float) -> float:
    """Fill in scene start/end times. Returns total seconds."""
    clock = 0.0
    for scene in script.scenes:
        scene.start = clock
        for sentence in scene.sentences:
            clock += sentence_duration(sentence, wpm)
        scene.end = clock
    return clock


def format_timestamp(seconds: float, separator: str = ",") -> str:
    """Format seconds as HH:MM:SS,mmm (SRT) or HH:MM:SS.mmm (WebVTT)."""
    total_ms = int(round(max(0.0, seconds) * 1000))
    hours, remainder = divmod(total_ms, 3600000)
    minutes, remainder = divmod(remainder, 60000)
    secs, millis = divmod(remainder, 1000)
    return "%02d:%02d:%02d%s%03d" % (hours, minutes, secs, separator, millis)


def format_clock(seconds: float) -> str:
    """Format seconds as MM:SS, or HH:MM:SS past one hour (YouTube style)."""
    total = int(math.floor(max(0.0, seconds)))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return "%d:%02d:%02d" % (hours, minutes, secs)
    return "%02d:%02d" % (minutes, secs)


def format_duration(seconds: float) -> str:
    """Human duration such as '4 min 12 sec'."""
    total = int(round(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return "%d h %02d min" % (hours, minutes)
    if minutes == 0:
        return "%d sec" % secs
    return "%d min %02d sec" % (minutes, secs)


def wrap_subtitle(text: str, width: int = 42) -> list:
    """Wrap cue text to lines of at most width chars.

    This never drops words. Keeping a cue to two lines is the job of
    _cue_chunks, which splits long sentences before wrapping.
    """
    lines = []
    for word in text.split():
        while len(word) > width:  # A single very long word: hard-split it.
            if lines and len(lines[-1]) < width:
                room = width - len(lines[-1]) - 1
                if room > 0:
                    lines[-1] = (lines[-1] + " " + word[:room]).strip()
                    word = word[room:]
                    continue
            lines.append(word[:width])
            word = word[width:]
        if not lines or len(lines[-1]) + 1 + len(word) > width:
            lines.append(word)
        else:
            lines[-1] = lines[-1] + " " + word
    return lines if lines else [""]


def _fits_cue(words: list, width: int, max_lines: int) -> bool:
    """True when words wrap into at most max_lines lines of width chars.

    Checking total character count is not enough: words of 30, 30, and
    20 characters total 82, yet wrap to three lines, and the third
    line used to be silently dropped from the subtitles.
    """
    return len(wrap_subtitle(" ".join(words), width)) <= max_lines


def _cue_chunks(sentence: str, width: int = 42, max_lines: int = 2) -> list:
    """Split a long sentence into chunks that fit one subtitle cue each.

    A chunk fits when it wraps to at most max_lines lines. When a
    chunk must break, it prefers to break after a comma or other
    clause punctuation instead of stranding two words in the next cue.
    """
    words = []
    for word in sentence.split():
        if len(word) > width:
            words.extend(word[i:i + width]
                         for i in range(0, len(word), width))
        else:
            words.append(word)
    chunks = []
    current = []
    for word in words:
        if _fits_cue(current + [word], width, max_lines):
            current.append(word)
            continue
        # Find the last clause break in the second half of the chunk.
        break_at = None
        running = 0
        total = len(" ".join(current))
        for position, existing in enumerate(current):
            running += len(existing) + (1 if position else 0)
            if existing.endswith((",", ";", ":")) \
                    and running >= total * 0.45:
                break_at = position
        if break_at is not None and break_at < len(current) - 1:
            chunks.append(" ".join(current[:break_at + 1]))
            current = current[break_at + 1:]
            # The carried-over tail plus the new word might still be
            # too big for one cue; flush the tail first if so.
            if not _fits_cue(current + [word], width, max_lines):
                chunks.append(" ".join(current))
                current = []
        else:
            chunks.append(" ".join(current))
            current = []
        current.append(word)
    if current:
        chunks.append(" ".join(current))
    return chunks or [sentence]


def build_cues(script: Script, wpm: float) -> list:
    """Build subtitle cues timed to match the storyboard estimate."""
    cues = []
    clock = 0.0
    for sentence in script.sentences:
        duration = sentence_duration(sentence, wpm)
        chunks = _cue_chunks(sentence)
        weights = [max(1, count_words(chunk)) for chunk in chunks]
        total_weight = sum(weights)
        for chunk, weight in zip(chunks, weights):
            span = duration * weight / total_weight
            cues.append(Cue(start=clock, end=clock + span, text=chunk))
            clock += span
    return cues


def render_srt(cues: list) -> str:
    blocks = []
    for number, cue in enumerate(cues, start=1):
        lines = wrap_subtitle(cue.text)
        blocks.append("%d\n%s --> %s\n%s" % (
            number,
            format_timestamp(cue.start, ","),
            format_timestamp(cue.end, ","),
            "\n".join(lines),
        ))
    return "\n\n".join(blocks) + "\n"


def _escape_vtt(text: str) -> str:
    """Escape text for WebVTT, where &, <, and > start markup."""
    return text.replace("&", "&amp;").replace("<", "&lt;") \
        .replace(">", "&gt;")


def render_vtt(cues: list) -> str:
    blocks = ["WEBVTT"]
    for cue in cues:
        lines = [_escape_vtt(line) for line in wrap_subtitle(cue.text)]
        blocks.append("%s --> %s\n%s" % (
            format_timestamp(cue.start, "."),
            format_timestamp(cue.end, "."),
            "\n".join(lines),
        ))
    return "\n\n".join(blocks) + "\n"


# Keyword heuristics for storyboard visual suggestions. Each entry maps a
# set of trigger words to a shot idea, so different narration gets
# different visuals instead of one repeated placeholder.
VISUAL_RULES = [
    ({"countdown", "timer", "deadline", "clock", "urgency", "urgent",
      "hurry", "midnight", "seconds", "closing"},
     "Large countdown timer on screen, ticking down as the narration "
     "describes the pressure"),
    ({"loss", "losing", "lose", "missing", "gaining", "gain", "stings"},
     "Balance-scale graphic: the loss side drops lower than the gain "
     "side as the comparison lands"),
    ({"price", "prices", "money", "cost", "costs", "pay", "paid", "buy",
      "bought", "sell", "cheap", "expensive", "discount", "sale", "dollar",
      "dollars", "budget", "spend", "spent"},
     "Close-up of a price tag or receipt, then animate the numbers "
     "changing as the narration lands"),
    ({"brain", "mind", "think", "thinking", "thought", "memory",
      "remember", "forget", "psychology", "bias", "feel", "feeling"},
     "Simple animated diagram of a head in profile with the key idea "
     "highlighted inside it"),
    ({"year", "years", "history", "ago", "century", "past", "ancient",
      "future", "tomorrow", "decade"},
     "Horizontal timeline that fills in as dates are mentioned, with the "
     "current point pulsing"),
    ({"percent", "percentage", "half", "double", "triple", "million",
      "billion", "thousand", "number", "numbers", "average", "rate"},
     "Animated bar or counter graphic that counts up to the spoken number"),
    ({"city", "country", "world", "map", "place", "places", "travel",
      "street", "home", "house", "school", "office", "shop", "store"},
     "Map or location shot that zooms from wide to the specific place "
     "being described"),
    ({"phone", "app", "apps", "computer", "internet", "online", "screen",
      "video", "videos", "youtube", "social", "media", "click"},
     "Screen recording style mock-up of a phone or browser, with the "
     "relevant button highlighted"),
    ({"food", "eat", "eating", "hungry", "taste", "coffee", "water"},
     "Overhead shot of the food or drink, then a quick zoom on the detail "
     "the narration names"),
    ({"danger", "dangerous", "risk", "risky", "trap", "trick", "scam",
      "warning", "careful", "mistake", "mistakes", "wrong", "fail"},
     "Warning-sign visual: the scene freezes, a red outline draws around "
     "the risky element"),
    ({"secret", "hidden", "nobody", "truth", "actually", "surprising",
      "surprise", "real", "really"},
     "Curtain or door reveal animation that opens on the hidden detail"),
    ({"first", "second", "third", "step", "steps", "finally", "next",
      "then", "list"},
     "Numbered step cards that appear one at a time and stay on screen"),
    ({"but", "however", "instead", "versus", "vs", "compare", "compared",
      "difference", "different", "while"},
     "Split-screen comparison with the two options labeled left and right"),
    ({"imagine", "example", "suppose", "picture", "story", "once"},
     "Short acted or illustrated mini-scene that plays out the example"),
    ({"people", "everyone", "everybody", "crowd", "person", "friend",
      "friends", "family", "customer", "customers"},
     "Crowd or street B-roll, then highlight one person to follow"),
    ({"how", "why", "question", "wonder", "ask", "asked"},
     "Big question card on screen, then the presenter answers to camera"),
]

FALLBACK_SHOTS = [
    "Presenter to camera with a lower-third naming the scene topic",
    "Whiteboard-style sketch drawn in time with the narration",
    "B-roll montage of everyday examples, cut on each new sentence",
    "Animated diagram built piece by piece as the idea is explained",
    "Close-up of a physical prop that stands in for the main idea",
    "Top-down desk shot: hands arrange cards or objects to show the point",
    "Full-screen keyword typography, one key word per sentence",
    "Slow zoom on a still illustration while labels fade in",
]


def _keywords(text: str, limit: int = 4) -> list:
    counts = Counter(
        word.lower() for word in WORD_RE.findall(text)
        if len(word) > 3 and word.lower() not in STOPWORDS
        and not word.isdigit()
    )
    return [word for word, _ in counts.most_common(limit)]


def _visual_candidates(scene: Scene) -> list:
    """Shot ideas for a scene, best keyword match first."""
    words = set(WORD_RE.findall(scene.narration.lower()))
    scored = []
    for order, (triggers, idea) in enumerate(VISUAL_RULES):
        score = len(words & triggers)
        if score:
            scored.append((-score, order, idea))
    scored.sort()
    candidates = [idea for _score, _order, idea in scored]
    if re.search(r"\d", scene.narration):
        candidates.append(
            "Animated counter or chart that lands on the spoken number")
    if "?" in scene.narration:
        candidates.append(
            "Big question card on screen, held for a beat before the answer")
    if '"' in scene.narration:
        candidates.append("Quote card with the spoken words typed on screen")
    return candidates



def visual_suggestions(script: Script) -> list:
    """One visual idea per scene, varied across the whole storyboard.

    A shot type already used for an earlier scene is skipped in favor of
    the next-best match, so a storyboard never repeats one placeholder.
    """
    used = set()
    suggestions = []
    for index, scene in enumerate(script.scenes):
        focus = _keywords(scene.narration, limit=2)
        # The same shot type may return with a different focus (a
        # countdown motif in the hook and the takeaway); an exact
        # repeat of shot plus focus is what looks like a placeholder.
        chosen = None
        for candidate in _visual_candidates(scene):
            if (candidate, tuple(focus)) not in used:
                chosen = candidate
                break
        if chosen is None:
            for offset in range(len(FALLBACK_SHOTS)):
                shot = FALLBACK_SHOTS[(index + offset) % len(FALLBACK_SHOTS)]
                if (shot, tuple(focus)) not in used:
                    chosen = shot
                    break
        if chosen is None:  # More scenes than shot types: reuse in order.
            chosen = FALLBACK_SHOTS[index % len(FALLBACK_SHOTS)]
        used.add((chosen, tuple(focus)))
        if focus:
            chosen = chosen + " (focus: %s)" % ", ".join(focus)
        suggestions.append(chosen)
    return suggestions


def on_screen_text(scene: Scene) -> str:
    """Short text to burn into the frame for this scene."""
    if scene.title not in ("Opening",) and not scene.title.startswith("Scene "):
        return scene.title
    numbers = re.findall(r"[$]?\d[\d,.]*%?", scene.narration)
    if numbers:
        return numbers[0]
    words = [word for word in WORD_RE.findall(scene.narration)
             if word.lower() not in STOPWORDS]
    return " ".join(words[:4]).title() if words else scene.title


def _escape_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def render_storyboard(script: Script, title: str, wpm: float,
                      total_seconds: float) -> str:
    lines = [
        "# Storyboard: %s" % title,
        "",
        "- Scenes: %d" % len(script.scenes),
        "- Words: %d" % script.words,
        "- Estimated runtime: %s at %s words per minute"
        % (format_duration(total_seconds), _trim_number(wpm)),
        "- Timing is an estimate from the script. Adjust after recording.",
        "",
        "| Scene | Time | Duration | Narration | Visual suggestion | On-screen text |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    suggestions = visual_suggestions(script)
    for index, scene in enumerate(script.scenes):
        lines.append("| %d. %s | %s | %s | %s | %s | %s |" % (
            index + 1,
            _escape_cell(scene.title),
            format_clock(scene.start),
            format_duration(scene.end - scene.start),
            _escape_cell(scene.narration),
            _escape_cell(suggestions[index]),
            _escape_cell(on_screen_text(scene)),
        ))
    lines.append("")
    return "\n".join(lines)


def chapter_entries(script: Script) -> list:
    """Chapter (start_seconds, title) pairs, YouTube-valid.

    The first chapter starts at 0, and later chapters are at least
    10 seconds apart, because YouTube ignores chapter lists that
    break either rule. Scenes too close to the previous kept chapter
    are merged into it instead of producing an invalid list.
    """
    entries = []
    for scene in script.scenes:
        if entries and scene.start - entries[-1][0] < 10:
            continue
        title = scene.title
        if title == "Opening" or title.startswith("Scene "):
            title = on_screen_text(scene) or title
        entries.append((scene.start, title))
    if not entries:
        entries = [(0.0, "Opening")]
    return entries


def render_chapters(script: Script) -> str:
    """YouTube chapters: first line 00:00, at least 10 seconds apart."""
    lines = ["%s %s" % (format_clock(start), title)
             for start, title in chapter_entries(script)]
    if not lines[0].startswith("00:00"):
        lines[0] = "00:00 " + lines[0].split(" ", 1)[1]
    return "\n".join(lines) + "\n"


def _wrap_title(title: str, max_width: float, font_size: float,
                max_lines: int) -> list:
    """Greedy word wrap using an estimated average character width."""
    char_width = font_size * 0.62
    lines = []
    current = ""
    for word in title.split():
        while len(word) * char_width > max_width and len(word) > 1:
            room = max(1, int(max_width / char_width))
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:room])
            word = word[room:]
        candidate = (current + " " + word).strip()
        if len(candidate) * char_width <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines[:max_lines] if len(lines) > max_lines else lines


def _fit_title(title: str, max_width: float, start_size: float,
               max_lines: int):
    """Shrink the font until the wrapped title fits the line budget."""
    size = start_size
    while size > 28:
        lines = _wrap_title(title, max_width, size, max_lines + 2)
        if len(lines) <= max_lines:
            return size, lines
        size -= 6
    lines = _wrap_title(title, max_width, size, max_lines)
    shown = " ".join(lines)
    if len(shown) < len(" ".join(title.split())):
        # Truncated: say so with an ellipsis instead of cutting silently.
        last = lines[-1].rstrip()
        while last and (len(last) + 3) * size * 0.62 > max_width:
            last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
        lines[-1] = last + "..."
    return size, lines


def render_thumbnail(title: str, hook: str = "", channel: str = "",
                     width: int = 1280, height: int = 720) -> str:
    """Render a thumbnail as SVG with wrapped, auto-fitted title text.

    Works for the standard 1280x720 frame and the vertical 1080x1920
    frame. Long titles wrap and shrink instead of overflowing.
    """
    vertical = height > width
    margin = 90 if not vertical else 80
    max_width = width - margin * 2
    start_size = 118 if not vertical else 132
    max_lines = 4 if not vertical else 6
    font_size, lines = _fit_title(title, max_width, start_size, max_lines)
    line_height = font_size * 1.12
    block_height = line_height * len(lines)
    top = (height - block_height) / 2 - (30 if hook else 0)
    kicker = (channel or "Explainer").upper()
    if len(kicker) > 28:
        kicker = kicker[:25].rstrip() + "..."
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
        'viewBox="0 0 %d %d" role="img">' % (width, height, width, height),
        "<title>%s</title>" % xml_escape(title),
        "<defs>",
        '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">',
        '<stop offset="0" stop-color="#101828"/>',
        '<stop offset="1" stop-color="#1d3557"/>',
        "</linearGradient>",
        "</defs>",
        '<rect width="%d" height="%d" fill="url(#bg)"/>' % (width, height),
        '<circle cx="%d" cy="%d" r="%d" fill="#f4c542" opacity="0.16"/>'
        % (width - 140, 120, 300 if not vertical else 360),
        '<circle cx="%d" cy="%d" r="%d" fill="#2a9d8f" opacity="0.18"/>'
        % (110, height - 90, 240 if not vertical else 320),
        '<rect x="%d" y="%d" width="120" height="14" rx="7" fill="#f4c542"/>'
        % (margin, max(60, top - 120)),
        '<text x="%d" y="%d" font-family="Arial, Helvetica, sans-serif" '
        'font-size="34" font-weight="bold" letter-spacing="6" '
        'fill="#f4c542">%s</text>'
        % (margin, max(110, top - 64), xml_escape(kicker)),
    ]
    for offset, line in enumerate(lines):
        y = top + font_size + offset * line_height
        parts.append(
            '<text x="%d" y="%.0f" font-family="Arial, Helvetica, sans-serif" '
            'font-size="%.0f" font-weight="bold" fill="#ffffff">%s</text>'
            % (margin, y, font_size, xml_escape(line)))
    if hook:
        hook_lines = _wrap_title(hook, max_width, 42, 2)
        if len(" ".join(hook_lines)) < len(" ".join(hook.split())):
            hook_lines[-1] = hook_lines[-1].rstrip() + "..."
        hook_top = top + block_height + 70
        for offset, line in enumerate(hook_lines):
            parts.append(
                '<text x="%d" y="%.0f" font-family="Arial, Helvetica, '
                'sans-serif" font-size="42" fill="#dbe7ff">%s</text>'
                % (margin, hook_top + offset * 52, xml_escape(line)))
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def derive_hook(script: Script) -> str:
    """Pick a hook line: the first question, else the first sentence."""
    for sentence in script.sentences[:4]:
        if sentence.rstrip().endswith("?"):
            return sentence
    if script.sentences:
        first = script.sentences[0]
        return first if len(first) <= 110 else first[:107].rstrip() + "..."
    return ""


def title_options(title: str, hook: str, script: Script) -> list:
    """Three genuinely different title options for the upload pack."""
    clean = title.strip().rstrip(".")
    topic = clean
    changed = True
    while changed:
        changed = False
        for prefix in ("why ", "how ", "what is ", "what ", "the ",
                       "a ", "an "):
            if topic.lower().startswith(prefix):
                topic = topic[len(prefix):].strip()
                changed = True
                break
    topic = topic[:1].upper() + topic[1:] if topic else clean
    keywords = _keywords(script.sentences[0] if script.sentences else "",
                         limit=3)
    candidates = [clean]
    if hook and hook.strip().rstrip(".?").lower() != clean.lower():
        candidates.append(hook.strip())
    # "How X Actually Works" only reads well when X is a short noun
    # phrase, not a full clause such as "a timer makes you hurry".
    verbs = {"makes", "make", "is", "are", "was", "were", "works",
             "happens", "changes", "hurry", "loves", "hates", "wants"}
    topic_words = set(topic.lower().replace('"', "").split())
    if len(topic.split()) <= 6 and not (topic_words & verbs):
        candidates.extend([
            "How %s Actually Works" % topic,
            "Why %s Matters More Than You Think" % topic,
            "What Nobody Tells You About %s" % topic,
        ])
    candidates.extend([
        "%s (And What to Do About It)" % clean,
        "The Story Behind: %s" % clean,
        "%s, Explained in Plain Words" % clean,
    ])
    if keywords:
        candidates.append("%s: The %s Story" % (topic, keywords[0].title()))
    options = []
    seen = set()
    for candidate in candidates:
        if len(candidate) > 100:  # YouTube title limit.
            candidate = candidate[:97].rstrip() + "..."
        key = candidate.lower()
        if candidate and key not in seen:
            seen.add(key)
            options.append(candidate)
        if len(options) == 3:
            break
    while len(options) < 3:  # Extremely defensive; candidates cover this.
        options.append("%s (Part %d)" % (clean, len(options) + 1))
    return options


def suggest_tags(title: str, script: Script, extra_tags=None) -> list:
    """Deterministic tag suggestions from the title and script keywords."""
    tags = []
    seen = set()

    def add(tag, minimum=1):
        # YouTube tags are comma separated and reject angle brackets,
        # so a tag containing either would corrupt the pasted list.
        tag = re.sub(r"\s+", " ", str(tag).replace(",", " ")
                     .replace("<", "").replace(">", "")).strip().lower()
        if tag and tag not in seen and minimum <= len(tag) <= 60:
            seen.add(tag)
            tags.append(tag)

    for tag in extra_tags or []:
        add(tag)
    add(title.lower(), minimum=3)
    body = " ".join(script.sentences)
    for word in _keywords(title + " " + body, limit=10):
        add(word)
    # Generic discovery tags come before scene titles, so the 15-tag
    # cap cannot crowd them out (it used to: the sample pack had no
    # "explainer" tag at all).
    for generic in ("explainer", "explained", "how it works",
                    "educational video"):
        add(generic)
    generic_titles = {"opening", "the hook", "hook", "the trick",
                      "trick", "the takeaway", "takeaway",
                      "introduction", "intro", "conclusion", "outro"}
    for scene in script.scenes:
        if scene.title.lower() not in generic_titles \
                and not scene.title.startswith("Scene "):
            add(scene.title, minimum=3)
    # YouTube caps the whole tag list at 500 characters.
    kept, total = [], 0
    for tag in tags[:15]:
        if total + len(tag) + 2 > 500 and kept:
            break
        kept.append(tag)
        total += len(tag) + 2
    return kept


def render_upload_pack(script: Script, title: str, hook: str,
                       channel: str, tags: list, chapters: str,
                       total_seconds: float) -> str:
    options = title_options(title, hook, script)
    short_tags = [tag for tag in tags if len(tag) <= 24][:3]
    hashtags = ["#" + re.sub(r"[^a-z0-9]+", "", tag) for tag in short_tags]
    hashtags = [tag for tag in hashtags if len(tag) > 1]
    if hook and script.sentences and hook.strip() == script.sentences[0]:
        first_lines = " ".join(script.sentences[1:3])
    else:
        first_lines = " ".join(script.sentences[:2])
    channel_line = channel or "[Your channel name]"
    lines = [
        "# YouTube Upload Pack: %s" % title,
        "",
        "Estimated runtime: %s. Generated by Explainer Pack; edit before "
        "publishing." % format_duration(total_seconds),
        "",
        "## Title options (pick one)",
        "",
    ]
    for number, option in enumerate(options, start=1):
        lines.append("%d. %s" % (number, option))
    lines.extend([
        "",
        "## Description skeleton",
        "",
        hook or first_lines,
        "",
        first_lines,
        "",
        "In this video from %s, we break the idea down step by step, with "
        "examples you can check for yourself." % channel_line,
        "",
        "Chapters:",
        chapters.rstrip(),
        "",
        "Links mentioned in the video:",
        "- [Add source link 1]",
        "- [Add source link 2]",
        "",
        "New explainers every week. Subscribe so you do not miss the next "
        "one.",
        "",
        " ".join(hashtags),
        "",
        "## Tags (comma separated, paste into YouTube Studio)",
        "",
        ", ".join(tags),
        "",
        "## Pinned comment",
        "",
        "Which part surprised you most: the opening example, or the "
        "explanation near the end? Tell me below, and suggest the next "
        "topic you want explained.",
        "",
        "## Thumbnail",
        "",
        "Use thumbnail.svg (1280x720) for the main video and "
        "thumbnail-vertical.svg (1080x1920) for Shorts. YouTube needs PNG "
        "or JPG, so export the SVG from any browser or design tool first.",
        "",
        "## Before you publish",
        "",
        "- [ ] Title chosen and under 70 characters where possible",
        "- [ ] Thumbnail exported as PNG and readable at small size",
        "- [ ] subtitles.srt uploaded, or captions checked in YouTube Studio",
        "- [ ] Chapters pasted into the description (first line is 00:00)",
        "- [ ] Links and sources added to the description",
        "- [ ] Pinned comment posted after publishing",
        "",
    ])
    return "\n".join(lines)


def render_teleprompter(script: Script, title: str) -> str:
    lines = [title.upper(), "=" * min(len(title), 60), ""]
    for scene in script.scenes:
        lines.append("[%s] %s" % (format_clock(scene.start),
                                  scene.title.upper()))
        lines.append("")
        for sentence in scene.sentences:
            lines.append(sentence)
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


OUTPUT_FILES = [
    "storyboard.md",
    "subtitles.srt",
    "subtitles.vtt",
    "chapters.txt",
    "thumbnail.svg",
    "thumbnail-vertical.svg",
    "upload-pack.md",
    "teleprompter.txt",
    "manifest.json",
]


def build_pack(script: Script, title: str, wpm: float, hook: str = "",
               channel: str = "", extra_tags=None,
               source_name: str = "") -> dict:
    """Build every output file's contents. Returns {filename: text}."""
    total_seconds = assign_timing(script, wpm)
    cues = build_cues(script, wpm)
    chapters = render_chapters(script)
    tags = suggest_tags(title, script, extra_tags)
    suggestions = visual_suggestions(script)
    effective_hook = hook or derive_hook(script)
    manifest = {
        "tool": "explainer-pack",
        "version": __version__,
        "title": title,
        "source": source_name,
        "words_per_minute": int(wpm) if float(wpm).is_integer() else wpm,
        "word_count": script.words,
        "sentence_count": len(script.sentences),
        "scene_count": len(script.scenes),
        "estimated_duration_seconds": round(total_seconds, 2),
        "estimated_duration": format_duration(total_seconds),
        "hook": effective_hook,
        "tags": tags,
        "chapters": [
            {"time": format_clock(start), "title": title,
             "start_seconds": round(start, 2)}
            for start, title in chapter_entries(script)
        ],
        "scenes": [
            {
                "index": index + 1,
                "title": scene.title,
                "start_seconds": round(scene.start, 2),
                "end_seconds": round(scene.end, 2),
                "word_count": scene.words,
                "sentence_count": len(scene.sentences),
                "narration": scene.narration,
                "visual_suggestion": suggestions[index],
                "on_screen_text": on_screen_text(scene),
            }
            for index, scene in enumerate(script.scenes)
        ],
        "outputs": list(OUTPUT_FILES),
    }
    return {
        "storyboard.md": render_storyboard(script, title, wpm, total_seconds),
        "subtitles.srt": render_srt(cues),
        "subtitles.vtt": render_vtt(cues),
        "chapters.txt": chapters,
        "thumbnail.svg": render_thumbnail(title, effective_hook, channel),
        "thumbnail-vertical.svg": render_thumbnail(
            title, effective_hook, channel, width=1080, height=1920),
        "upload-pack.md": render_upload_pack(
            script, title, effective_hook, channel, tags, chapters,
            total_seconds),
        "teleprompter.txt": render_teleprompter(script, title),
        "manifest.json": json.dumps(manifest, indent=2, ensure_ascii=False)
        + "\n",
    }


def check_script(script: Script, wpm: float) -> dict:
    """Analyze a script for pacing and hook problems."""
    total_seconds = assign_timing(script, wpm)
    sentences = script.sentences
    lengths = [count_words(sentence) for sentence in sentences]
    long_sentences = [
        (index + 1, length, sentence)
        for index, (length, sentence) in enumerate(zip(lengths, sentences))
        if length > 25
    ]
    opening_words = []
    for sentence in sentences[:2]:
        opening_words.extend(WORD_RE.findall(sentence.lower()))
    opening_text = " ".join(sentences[:2])
    has_hook = bool(
        "?" in opening_text
        or re.search(r"\d", opening_text)
        or set(opening_words) & HOOK_WORDS
    )
    warnings = list(script.warnings)
    if not has_hook:
        warnings.append(
            "No clear hook in the first two sentences. Open with a "
            "question, a surprising number, or a promise of what the "
            "viewer will learn.")
    if long_sentences:
        warnings.append(
            "%d sentence(s) run over 25 words. Long sentences are hard to "
            "say in one breath and hard to subtitle; consider splitting "
            "them." % len(long_sentences))
    if sentences and sum(lengths) / len(lengths) > 22:
        warnings.append(
            "Average sentence length is %.1f words, which may feel dense. "
            "Explainer narration usually lands near 12 to 18 words per "
            "sentence." % (sum(lengths) / len(lengths)))
    if total_seconds < 45:
        warnings.append(
            "Estimated runtime is under 45 seconds. That suits a Short, "
            "but it is short for a full explainer.")
    chapters = chapter_entries(script)
    if len(chapters) < 3:
        warnings.append(
            "Only %d YouTube chapter(s) survive the 10-second spacing "
            "rule, and YouTube needs at least 3 chapters before it "
            "shows any. Add headings further apart, or lengthen the "
            "scenes between them, if you want chapters."
            % len(chapters))
    cues = build_cues(script, wpm)
    fast_cues = [
        cue for cue in cues
        if cue.end > cue.start
        and len(cue.text) / (cue.end - cue.start) > 21
    ]
    fastest_cps = max(
        (len(cue.text) / (cue.end - cue.start) for cue in cues
         if cue.end > cue.start), default=0.0)
    if fast_cues:
        warnings.append(
            "%d subtitle cue(s) flash by faster than 21 characters "
            "per second (fastest %.0f), which is hard to read. Shorter "
            "words, a slower --wpm, or splitting those sentences will "
            "help." % (len(fast_cues), fastest_cps))
    if len(script.scenes) == 1 and script.words > 300:
        warnings.append(
            "The whole script is one scene. Add Markdown headings such as "
            "'## The problem' to get chapters and a clearer storyboard.")
    return {
        "word_count": script.words,
        "sentence_count": len(sentences),
        "scene_count": len(script.scenes),
        "duration_seconds": total_seconds,
        "average_sentence_words": (sum(lengths) / len(lengths))
        if lengths else 0.0,
        "longest_sentence_words": max(lengths) if lengths else 0,
        "long_sentences": long_sentences,
        "has_hook": has_hook,
        "chapter_count": len(chapters),
        "fastest_cue_chars_per_second": fastest_cps,
        "warnings": warnings,
    }


def title_from_filename(path) -> str:
    stem = Path(path).stem
    words = re.split(r"[-_]+", stem)
    title = " ".join(word for word in words if word).strip()
    return title[:1].upper() + title[1:] if title else "Untitled Explainer"
