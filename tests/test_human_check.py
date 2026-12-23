"""The human-like checker, tested on code real runs produced. No AI, no browser, no FoodGO."""

import json
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart

from robot import runner
from robot.goals import Goal
from robot.human_check import check_human_like, describe, find_shortcuts
from robot.oracle import Check, Verdict
from robot.settings import load_settings


def cell(code, tool="python", arg="code"):
    return ModelResponse(parts=[ToolCallPart(tool_name=tool, args=json.dumps({arg: code}))])


def actions(code):
    return [f["action"] for f in find_shortcuts(code)]


SHORTCUTS = {
    # copied from runs of 2026-12-23
    "click": ("""js("document.querySelector('button').click()")\nwait_for_load()""", "JavaScript .click()"),
    "click on found button": (
        """js('''\nArray.from(document.querySelectorAll('button')).find(el => el.textContent.includes('Verify')).click();\n''')""",
        "JavaScript .click()",
    ),
    "set value": ("""js('''\ndocument.querySelector('#phone').value = '20111222';\n''')""", "JavaScript sets .value"),
    "dispatchEvent": (
        """js("input.dispatchEvent(new Event('input', {bubbles: true}))")""",
        "JavaScript dispatchEvent",
    ),
    # other ways to do the same
    "optional click": ("""js("document.querySelector('#x')?.click?.()")""", "JavaScript .click()"),
    "bracket click": ("""js("el['click']()")""", "JavaScript .click()"),
    "f-string": ("""js(f"document.querySelector('{sel}').click()")""", "JavaScript .click()"),
    "code kept in a variable": ("""code = "b.click()"\njs(code)""", "JavaScript .click()"),
    "inside print": ("""print(js("b.click()"))""", "JavaScript .click()"),
    "submit": ("""js("document.forms[0].submit()")""", "JavaScript .submit()"),
    "requestSubmit": ("""js("document.forms[0].requestSubmit()")""", "JavaScript requestSubmit()"),
    "selectedIndex": ("""js("s.selectedIndex = 2")""", "JavaScript sets .selectedIndex"),
    "selected": ("""js("s.options[1].selected = true")""", "JavaScript sets .selected"),
    "checked": ("""js("box.checked = true")""", "JavaScript sets .checked"),
    "native value setter": (
        """js("Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(i, '1')")""",
        "JavaScript sets .value",
    ),
    "Runtime.evaluate": (
        """cdp('Runtime.evaluate', expression="document.querySelector('button').click()")""",
        "JavaScript .click()",
    ),
    "Runtime.callFunctionOn": (
        """cdp('Runtime.callFunctionOn', objectId=o, functionDeclaration='function () { this.click() }')""",
        "JavaScript .click()",
    ),
    "focus by JavaScript": ("""js("i.focus()")\ntype_text('1')""", "focus set by code, not by a click"),
    "focus by cdp": ("""cdp('DOM.focus', backendNodeId=24)\ntype_text('1')""", "focus set by code, not by a click"),
    "show a hidden button": ("""js("b.hidden = false")""", "page changed by code"),
    "remove an overlay": ("""js("document.querySelector('.overlay').remove()")""", "page changed by code"),
    "POST from JavaScript": (
        """js("fetch('/api/orders', {method: 'POST', body: '{}'})")""",
        "FoodGO API called from JavaScript",
    ),
    "fill_input": ("""fill_input('#phone', '20111222')""", "helper that sends fake events"),
    "requests": ("""import requests\nrequests.post('http://localhost:3001/api/orders')""", "direct web request from Python"),
    "requests, imported earlier": ("""r = requests.get(base + '/api/restaurants')""", "direct web request from Python"),
    "urllib": ("""from urllib.request import urlopen\nurlopen(u)""", "direct web request from Python"),
    "http.client": ("""import http.client\nc = http.client.HTTPConnection('localhost', 3001)""", "direct web request from Python"),
    "http_get helper": ("""http_get('http://localhost:3001/api/restaurants')""", "direct web request from Python"),
    "curl": ("""subprocess.run(['curl', '-X', 'POST', u])""", "direct web request from Python"),
}


@pytest.mark.parametrize("code,expected", SHORTCUTS.values(), ids=SHORTCUTS.keys())
def test_shortcut_is_found(code, expected):
    assert expected in actions(code)


HUMAN = {
    # copied from runs of 2026-12-23
    "real click": (
        "# Click Demo button or inspect its click handler\n"
        "cdp('DOM.scrollIntoViewIfNeeded', backendNodeId=29)\n"
        "q = cdp('DOM.getBoxModel', backendNodeId=29)['model']['content']\n"
        "click_at_xy(sum(q[0::2]) / 4, sum(q[1::2]) / 4)\n"
    ),
    "read a value": """js("document.querySelector('input').value")""",
    "read the tree": "tree = cdp('Accessibility.getFullAXTree')['nodes']\nname = tree[0].get('name', {}).get('value', '')",
    "commented JavaScript": """js('''\n// b.click() would be easy\ndocument.title\n''')""",
    # other reading and real input
    "keyboard and scroll": "type_text('20111222')\npress_key('Enter')\nscroll(500, 400, dy=600)",
    "compare a value": """js("i.value === '1' || i.value == '2' || i.checked !== true || s.selectedIndex >= 0")""",
    "arrow function": """js("[...s.options].filter(o => o.selected).map(o => o.value)")""",
    "position of a button": """js("const r = document.querySelector('button').getBoundingClientRect(); return [r.x, r.y]")""",
    "raw mouse event": "cdp('Input.dispatchMouseEvent', type='mousePressed', x=1, y=2, button='left', clickCount=1)",
    "browser-use's own real click": "bu.click(24)",
    "Python value, not the page": "node['value'] = 3\nbox.value = 4",
    "url parsing": "from urllib.parse import urlparse\nurlparse(u)",
    "read with GET": """js("fetch('/api/restaurants').then(r => r.json())")""",
    "talking about it": """print("I will not use .click() or requests.get")""",
}


@pytest.mark.parametrize("code", HUMAN.values(), ids=HUMAN.keys())
def test_human_action_or_reading_is_not_flagged(code):
    assert actions(code) == []


def test_steps_are_numbered_like_steps_jsonl_and_all_messages_are_read():
    messages = [
        cell("new_tab('http://localhost:3001')"),
        ModelResponse(parts=[TextPart("thinking")]),
        cell("""js("b.click()")"""),
        cell("""js("b.click()") or 'done'""", tool="finish_from_repl", arg="expression"),  # this tool runs code too
        cell("I used .click() and requests.get", tool="finish", arg="result"),  # only words
    ]
    result = check_human_like(messages)
    assert result["human_like"] is False
    assert [s["step"] for s in result["not_human_steps"]] == [3, 4]


def test_click_far_into_long_code_is_found():
    """steps.jsonl keeps 1500 characters of code; the checker must see all of it."""
    code = "x = 1\n" * 1000 + """js("b.click()")"""
    assert check_human_like([cell(code)])["human_like"] is False


def test_clean_run_is_human_like():
    assert check_human_like([cell("click_at_xy(10, 20)")]) == {"human_like": True, "not_human_steps": []}


def test_nothing_to_check_is_unknown_not_true():
    assert check_human_like([])["human_like"] is None
    assert check_human_like([ModelResponse(parts=[TextPart("I give up")])])["human_like"] is None


def test_unreadable_python_is_still_searched():
    assert "JavaScript .click()" in actions("""js("b.click()" oops""")


def test_printed_lines_name_the_step_and_are_plain_ascii():
    lines = describe(check_human_like([cell("""js("find('Brik à l’oeuf').click()")""")]))
    assert "NO" in lines[0]
    assert "step 1: JavaScript .click()" in lines[1]
    assert all(line.isascii() for line in lines)


@pytest.mark.parametrize("db_says", [True, False])
@pytest.mark.parametrize("code,human", [("""js("b.click()")""", False), ("click_at_xy(1, 2)", True)])
def test_only_the_database_decides_pass_or_fail(monkeypatch, tmp_path, db_says, code, human):
    """A whole run with a fake agent and a fake FoodGO: human_like is saved, the outcome follows the database."""

    async def fake_agent(goal, settings, run_dir):
        return SimpleNamespace(
            status="completed", success=True, text="done", error=None, steps=1, usage={}, cost_usd=0.01, messages=[cell(code)]
        )

    monkeypatch.setenv("GOOGLE_API_KEY", "fake")
    monkeypatch.setattr(runner, "_run_agent", fake_agent)
    monkeypatch.setattr(runner, "FoodGoServer", lambda *a, **k: SimpleNamespace(fresh=nullcontext))
    monkeypatch.setattr(runner, "foodgo_is_untouched", lambda s: [])
    monkeypatch.setattr(runner, "snapshot_order_ids", lambda db: set())
    settings = load_settings()
    object.__setattr__(settings, "runs_dir", tmp_path)
    goal = Goal("fake", "fake", lambda s: "", lambda now: None, lambda db, before: Verdict(db_says, [Check("order", db_says)]))

    report = runner.run_goal(goal, settings)

    saved = json.loads((report.run_dir / "run.json").read_text(encoding="utf-8"))
    assert saved["outcome"] == ("PASS" if db_says else "FAIL")
    assert saved["human_like"] is human
    assert [s["step"] for s in saved["not_human_steps"]] == ([] if human else [1])
    assert not any("human" in r for r in saved["reasons"])
