"""Port of upstream ``src/utils/transcript.ts``: the shared markup for video transcripts."""

import math
from dataclasses import dataclass

from pydefuddle.utils.dom import escape_html


@dataclass
class TranscriptSegment:
    # Seconds
    start: float
    text: str
    speaker_change: bool = False
    speaker: int | None = None


@dataclass
class TranscriptChapter:
    title: str
    start: float


@dataclass
class Transcript:
    html: str
    text: str


def format_timestamp(seconds: float) -> str:
    if math.isnan(seconds):
        return "NaN:NaN"
    whole = int(seconds)
    hours, minutes, rest = whole // 3600, whole % 3600 // 60, whole % 60
    return f"{hours}:{minutes:02d}:{rest:02d}" if hours > 0 else f"{minutes}:{rest:02d}"


def _number(value: float) -> str:
    """The number as JavaScript prints it: without ``.0``."""
    if math.isnan(value):
        return "NaN"
    return str(int(value)) if value == int(value) else repr(value)


def build_transcript(
    site: str, segments: list[TranscriptSegment], chapters: list[TranscriptChapter] | None = None
) -> Transcript:
    """Build the HTML and the Markdown text. A chapter title comes before the first segment in the chapter."""
    pending = sorted(chapters or [], key=lambda chapter: chapter.start)
    html: list[str] = []
    text: list[str] = []
    for segment in segments:
        while pending and pending[0].start <= segment.start:
            title = pending.pop(0).title
            html.append(f"<h3>{escape_html(title)}</h3>")
            if text:
                text.append("")
            text += [f"### {title}", ""]
        timestamp = format_timestamp(segment.start)
        speaker = f" speaker-{segment.speaker}" if segment.speaker is not None else ""
        time_html = (
            f'<strong><span class="timestamp" data-timestamp="{_number(segment.start)}">{timestamp}</span></strong>'
        )
        html.append(f'<p class="transcript-segment{speaker}">{time_html} · {escape_html(segment.text)}</p>')
        if segment.speaker_change and text:
            text.append("")
        text.append(f"**{timestamp}** · {segment.text}")
    lines = "\n".join(html)
    return Transcript(f'<div class="{site} transcript">\n<h2>Transcript</h2>\n{lines}\n</div>', "\n".join(text))
