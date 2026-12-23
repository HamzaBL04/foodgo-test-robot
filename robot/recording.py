"""Turn the agent's transcript into files: steps.jsonl and one image per screenshot.

browser-use 1.0 has no per-step history object, so we read `result.messages`.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydantic_ai.messages import BinaryContent, ModelRequest, ModelResponse, TextPart, ToolCallPart, ToolReturnPart

_MAX_TEXT = 1500
_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}


def _cut(text: str) -> str:
    return text if len(text) <= _MAX_TEXT else text[:_MAX_TEXT] + f"... [{len(text)} chars]"


def _walk(value: Any) -> Iterator[Any]:
    if isinstance(value, (list, tuple)):
        for v in value:
            yield from _walk(v)
    else:
        yield value


def _describe(value: Any, save_image) -> str:
    """Text for a tool result; images are saved to files and replaced by their file name."""
    parts: list[str] = []
    for item in _walk(value):
        if isinstance(item, BinaryContent) and item.is_image:
            parts.append(f"[screenshot: {save_image(item)}]")
        elif isinstance(item, str):
            parts.append(item)
        elif item is not None:
            parts.append(json.dumps(item, default=str, ensure_ascii=False))
    return _cut("\n".join(parts))


def save_transcript(messages: list, run_dir: Path) -> dict[str, int]:
    """Write steps.jsonl and screenshots/. Returns {'steps': n, 'screenshots': n}."""
    shots_dir = run_dir / "screenshots"
    shots_dir.mkdir(parents=True, exist_ok=True)
    steps: list[dict] = []
    shots = 0

    def make_saver(step_no: int):
        def save(img: BinaryContent) -> str:
            nonlocal shots
            shots += 1
            name = f"step{step_no:03d}_{shots:03d}.{_EXT.get(img.media_type, 'bin')}"
            (shots_dir / name).write_bytes(img.data)
            return f"screenshots/{name}"

        return save

    current: dict | None = None
    for m in messages:
        if isinstance(m, ModelResponse):
            current = {
                "step": len(steps) + 1,
                "time": m.timestamp.isoformat() if m.timestamp else None,
                "tokens_in": m.usage.input_tokens,
                "tokens_out": m.usage.output_tokens,
                "said": _cut("\n".join(p.content for p in m.parts if isinstance(p, TextPart))),
                "did": [
                    {"tool": p.tool_name, "args": _cut(p.args if isinstance(p.args, str) else json.dumps(p.args, default=str))}
                    for p in m.parts
                    if isinstance(p, ToolCallPart)
                ],
                "results": [],
            }
            steps.append(current)
        elif isinstance(m, ModelRequest) and current is not None:
            save = make_saver(current["step"])
            for p in m.parts:
                if isinstance(p, ToolReturnPart):
                    current["results"].append(_describe(p.content, save))
                else:  # user text or an attached screenshot
                    content = getattr(p, "content", None)
                    if content is not None and any(isinstance(i, BinaryContent) for i in _walk(content)):
                        current["results"].append(_describe(content, save))

    with open(run_dir / "steps.jsonl", "w", encoding="utf-8") as f:
        for s in steps:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    return {"steps": len(steps), "screenshots": shots}
