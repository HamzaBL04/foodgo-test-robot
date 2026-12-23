"""Did the agent act like a person (real mouse and keyboard), or did it take shortcuts through code?

This never decides PASS or FAIL; only the database does. It reads the code the agent ran and looks for
known ways to click, type, submit or change the page without a real mouse or keyboard.
It matches patterns, so unusual code (for example text glued together from pieces) can fool it.

Allowed: click_at_xy, type_text, press_key, scroll, browser-use's own bu.click / bu.type (real mouse events,
and they refuse covered targets), and reading the page with JavaScript or CDP.
"""

from __future__ import annotations

import ast
import re
import warnings
from typing import Any

from pydantic_ai.messages import ModelResponse, ToolCallPart

_SNIPPET = 160


def _member(names: str) -> str:
    """.name or ['name']"""
    return rf"(?:\.\s*(?:{names})\b|\[\s*['\"`](?:{names})['\"`]\s*\])"


_CALLED = r"\s*(?:\?\.\s*)?(?:\(|\.\s*(?:call|apply|bind)\b)"
_SET = r"\s*[-+*/|&?]{0,2}=(?![=>])"  # = or += but not ==, === or =>

# Looked for inside the text strings of the agent's Python: js("..."), cdp('Runtime.evaluate', expression="..."), etc.
_IN_STRINGS = [
    ("JavaScript .click()", _member("click") + _CALLED),
    ("JavaScript .submit()", _member("submit") + _CALLED),
    ("JavaScript requestSubmit()", r"\brequestSubmit\b"),
    ("JavaScript dispatchEvent", r"\bdispatchEvent\b"),
    ("JavaScript sets .value", _member("value|valueAsNumber|valueAsDate") + _SET),
    ("JavaScript sets .value", r"\bgetOwnPropertyDescriptor\s*\(.*?\)\s*\??\.\s*set\b|\bsetRangeText\b|\bexecCommand\b"),
    ("JavaScript sets .checked", _member("checked") + _SET),
    ("JavaScript sets .selectedIndex", _member("selectedIndex") + _SET),
    ("JavaScript sets .selected", _member("selected") + _SET),
    ("focus set by code, not by a click", _member("focus") + _CALLED + r"|\bDOM\.focus\b"),
    (
        "page changed by code",
        _member("innerHTML|outerHTML|innerText|textContent|hidden|disabled|readOnly|className") + _SET
        + r"|" + _member("style") + r"\s*\.\s*\w+" + _SET
        + r"|" + _member("setAttribute|removeAttribute|toggleAttribute|insertAdjacentHTML|setProperty|setItem") + _CALLED
        + r"|" + _member("classList") + r"\s*\.\s*(?:add|remove|toggle|replace)\s*\("
        + r"|" + _member("remove") + r"\s*\(\s*\)"
        + r"|\bDOM\.(?:setAttribute\w*|setNode\w+|setOuterHTML|setFileInputFiles|removeNode|removeAttribute)\b"
        + r"|\bPage\.setDocumentContent\b",
    ),
    (
        "FoodGO API called from JavaScript",
        r"\bmethod['\"`]?\s*:\s*['\"`](?:POST|PUT|PATCH|DELETE)\b"
        r"|\.\s*open\s*\(\s*['\"`](?:POST|PUT|PATCH|DELETE)\b|\bsendBeacon\b",
    ),
]

# Looked for in the whole cell (comments already removed).
_IN_CODE = [
    ("helper that sends fake events", r"\b(?:fill_input|dispatch_key)\b"),
    (
        "direct web request from Python",
        r"\bimport\b[^\n;]*\b(?:requests|httpx|aiohttp|urllib3)\b|\bfrom\s+(?:requests|httpx|aiohttp|urllib3)\b"
        r"|\b(?:requests|httpx)\.(?:get|post|put|patch|delete|head|options|request|Session|session|Client|AsyncClient)\b"
        r"|\burllib\.request\b|\bfrom\s+urllib\s+import\b[^\n]*\brequest\b|\burlopen\b"
        r"|\bhttp\.client\b|\bfrom\s+http\s+import\b[^\n]*\bclient\b|\bHTTPS?Connection\b"
        r"|\bhttp_get\b|\bcurl\b|\bInvoke-(?:WebRequest|RestMethod)\b",
    ),
]

_IN_STRINGS = [(label, re.compile(p, re.I | re.S)) for label, p in _IN_STRINGS]
_IN_CODE = [(label, re.compile(p)) for label, p in _IN_CODE]

# Text given to these is a message to people, not code. js(...) inside print(...) is still checked.
_TALK = {"print", "finish", "report_issue"}


def _strings_and_code(source: str) -> tuple[list[str], str]:
    """The text strings in a Python cell, and the cell itself without comments."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # "\d" in the agent's strings is not our problem
            tree = compile(source, "<cell>", "exec", flags=ast.PyCF_ONLY_AST | ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
            for n in ast.walk(tree):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _TALK:
                    for a in [*n.args, *(k.value for k in n.keywords)]:
                        if isinstance(a, ast.Constant) and isinstance(a.value, str):
                            a.value = ""
            strings: list[str] = []
            for n in ast.walk(tree):
                if isinstance(n, ast.JoinedStr):  # f"...": keep the pieces together
                    strings.append("".join(str(v.value) if isinstance(v, ast.Constant) else "_" for v in n.values))
                elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                    strings.append(n.value)
            return strings, ast.unparse(tree)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return [source], source  # not readable as Python: search it as plain text, so nothing slips through


def _snippet(text: str, m: re.Match) -> str:
    start = text.rfind("\n", 0, m.start()) + 1
    end = text.find("\n", m.end())
    line = text[start : end if end != -1 else len(text)]
    if len(line) > _SNIPPET:  # keep the match visible in a long line
        at = max(0, m.start() - start - _SNIPPET // 2)
        line = line[at : at + _SNIPPET]
    return line.strip()


def find_shortcuts(source: str) -> list[dict[str, str]]:
    """Every shortcut in one piece of agent code: [{'action': ..., 'code': ...}], one entry per kind."""
    strings, code = _strings_and_code(source)
    # A JavaScript line that is only a comment does nothing ("// Click the + button").
    strings = [re.sub(r"(?m)^[ \t]*//.*$", "", s) for s in strings]
    found: dict[str, str] = {}
    for patterns, texts in ((_IN_STRINGS, strings), (_IN_CODE, [code])):
        for label, pattern in patterns:
            for text in texts:
                if label not in found and (m := pattern.search(text)):
                    found[label] = _snippet(text, m)
    return [{"action": label, "code": snippet} for label, snippet in found.items()]


def _code_in(call: ToolCallPart) -> list[str]:
    """The code in one tool call. finish(...) carries only the agent's closing words, so it has none."""
    if call.tool_name == "finish":
        return []
    try:
        args: Any = call.args_as_dict()
    except Exception:
        args = call.args
    values = args.values() if isinstance(args, dict) else [args]
    return [v for v in values if isinstance(v, str) and v.strip()]


def check_human_like(messages: list) -> dict[str, Any]:
    """Fields for run.json. Reads the full messages, because steps.jsonl cuts long code. Same step numbers as steps.jsonl."""
    step, ran_code, bad = 0, False, []
    for m in messages:
        if not isinstance(m, ModelResponse):
            continue
        step += 1
        found: list[dict[str, str]] = []
        for part in m.parts:
            if isinstance(part, ToolCallPart):
                for source in _code_in(part):
                    ran_code = True
                    found += find_shortcuts(source)
        if found:
            bad.append({"step": step, "found": found})
    if not ran_code:
        return unknown("the agent ran no code, so there was nothing to check")
    return {"human_like": not bad, "not_human_steps": bad}


def unknown(why: str) -> dict[str, Any]:
    return {"human_like": None, "human_like_note": why, "not_human_steps": []}


def describe(data: dict) -> list[str]:
    """Lines to print after a run. Plain ASCII, so a Windows console can never choke on the agent's code."""
    verdict = data.get("human_like")
    if verdict is None:
        lines = [f"human-like: unknown ({data.get('human_like_note', 'not checked')})"]
    elif verdict:
        lines = ["human-like: yes (no shortcut found)"]
    else:
        lines = [f"human-like: NO, {len(data['not_human_steps'])} step(s) took a shortcut (does not change PASS/FAIL)"]
        for s in data["not_human_steps"]:
            lines += [f"  step {s['step']}: {f['action']}: {f['code']}" for f in s["found"]]
    return [line.encode("ascii", "replace").decode() for line in lines]
