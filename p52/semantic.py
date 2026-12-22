from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ClipText:
    index: int
    clip_name: str
    source_start_s: float
    source_end_s: float
    text: str


def detect_impacts(clip_texts: list[ClipText]) -> set[int]:
    """Call Vertex AI / Gemini to classify which clip indices are impactful.
    Returns a set of 0-based clip indices. Requires VERTEX_PROJECT and VERTEX_LOCATION env vars.
    """
    if not clip_texts:
        return set()

    clips_for_prompt = [{"index": ct.index, "text": ct.text} for ct in clip_texts]
    prompt = build_transcript_prompt(clips_for_prompt)

    try:
        from google import genai
        client = genai.Client(vertexai=True, project=os.environ["VERTEX_PROJECT"], location=os.environ["VERTEX_LOCATION"])
        response = client.models.generate_content(model="gemini-2.5-pro", contents=prompt)
        raw = response.text
        return parse_impact_response(raw, total_clips=len(clip_texts))
    except Exception as exc:
        logger.warning("Gemini impact detection failed; falling back to no impact clips: %s", exc)
        return set()


def build_transcript_prompt(clips: list[dict]) -> str:
    clip_lines = "\n".join(f"[{c['index']}] {c['text']}" for c in clips)
    return f"""You are analyzing clips from a talking-head video for editing decisions.

Below are transcripts of each clip in sequence (numbered from 0).
Identify which clips contain a semantically impactful moment — key conclusions,
surprising statements, emphatic phrases, punchlines, or the peak of an argument.
These clips will receive a harder camera push-in (zoom punch) in editing.

Clips:
{clip_lines}

Return ONLY a JSON object with no explanation:
{{"impact_indices": [list of 0-based indices]}}

Select at most 20% of clips. If no clips are clearly impactful, return {{"impact_indices": []}}."""


def parse_impact_response(raw: str, total_clips: int) -> set[int]:
    """Parse Gemini's JSON response. Returns set of valid impact indices."""
    try:
        text = raw.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            text = "\n".join(lines[1:-1] if lines[-1] == "```" else lines[1:])
        data = json.loads(text)
        indices = data.get("impact_indices", [])
        if not isinstance(indices, list):
            return set()
        valid = {int(i) for i in indices if isinstance(i, (int, float)) and 0 <= int(i) < total_clips}
        max_count = max(1, round(total_clips * 0.20))
        if len(valid) > max_count:
            valid = set(sorted(valid)[:max_count])
        return valid
    except Exception:
        return set()
