# FoodGO test robot

A browser agent that uses [FoodGO](https://github.com/HamzaBL04/foodgo) like a real person and tells us whether it works.
FoodGO is **read only** here: the robot runs it, never edits it (every run checks `git status` in the FoodGO folder before and after).

## The rules

- **Success is decided by the FoodGO database**, never by what the agent says. The agent's own claim is saved, but only for comparison.
- **A provider outage is not a robot failure.** If the model provider fails and no order was placed, the run is `ERROR`, not `FAIL`.
- Every run has a **step limit, a time limit and a cost limit** (see `.env.example`).
- Every run saves its steps, screenshots, time and cost in `runs/<run id>/`.
- Some goals are **impossible on purpose** (for example ordering from Kram Snack after 10:30). For those, the right result is that the agent says it cannot be done, and the database shows no new order. *(Not built yet: step 1 has one goal.)*
- The browser may only open `http://localhost:3001`.
- The agent is told to **act only with a real mouse and keyboard**; JavaScript is for reading the page. After each run a checker looks at the code it ran and saves `human_like`. This never changes `PASS` or `FAIL`.

Results so far: [RESULTS.md](RESULTS.md).

## Setup (Windows)

Needs Python 3.11+, Node 22.14+ and Chrome.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env      # then open .env yourself and put your Google Gemini key in it
cd ..\foodgo
npm ci                      # not "npm install": keeps FoodGO's lockfile untouched
```

## Run

```powershell
.venv\Scripts\python -m pytest                  # tests without AI, free; the live test is left out
.venv\Scripts\python -m pytest -m live          # the live test: needs the key, uses your Gemini quota
.venv\Scripts\python -m robot order_dar_lella   # step 1 goal, needs the key, costs a few cents
```

Each run: stop FoodGO, `npm run seed`, start FoodGO on port 3001 with the test database in `test-data/`, remember the orders that already exist, let the agent work, then check the database.

### The result of a run

Decided by a fixed rule (`robot/outcome.py`). The first line that fits wins:

| Situation | Result | Exit code |
|---|---|---|
| The run could not start (no key yet, or Dar Lella is about to close at 23:30 Tunis time) | `SKIPPED` | 2 |
| Step, time or cost limit reached, FoodGO changed or did not start, or the robot itself broke (for example a wrong key) | `FAIL` | 1 |
| The model provider failed (408, 429, 5xx, timeout, connection error) and the database shows no new order | `ERROR` | 3 |
| Wrong order, no order, or more than one, even if the provider failed | `FAIL` | 1 |
| The correct order is there. If the provider failed afterwards, a note says so | `PASS` | 0 |

A run that reaches the time limit while the provider was failing stays `FAIL`, and the reasons say that the provider was failing too. `pytest -m live` shows an `ERROR` as skipped, with the reason.

### Calls to the model

- **Busy model (503 and other 5xx, 408, connection errors):** each call is retried up to 6 times, waiting about 1, 2, 4, 8, 16 and 32 seconds. The time limit of the run still applies.
- **Quota (429):** never retried. A used-up daily quota does not come back in a minute, and Google's client cannot tell it from the per-minute limit.
- **Pacing:** calls start at least 60 / `MAX_REQUESTS_PER_MINUTE` seconds apart (default 12 per minute, so 5 seconds), retries included. This keeps a run under Google's free limit of 15 per minute for `gemini-3.5-flash-lite`. Set it lower if your model's limit is lower; 0 turns it off. The waiting counts toward the time limit.

The agent itself gets a bit less than the time limit: browser start and stop are included, and browser-use keeps the last part for a final answer. With 900 seconds the agent is cut off after about 774.

## What a run saves (`runs/<run id>/`)

| File | What it is |
|---|---|
| `run.json` | goal, limits, time, steps, tokens, cost, model calls (count, waiting time, provider errors), the database checks, what the agent claimed, `human_like` (`true`, `false`, or `null` if there was nothing to check) with the offending steps, final result with reasons and notes |
| `steps.jsonl` | one line per model step: what it said, what it did, what came back |
| `screenshots/` | the screenshots the agent looked at |
| `foodgo-server.log` | FoodGO's own log |

## Honest limits

- **Browser lock:** it blocks page navigation to anything but FoodGO (other sites, other ports, IP addresses, `file:` pages). Images and background requests (for example map tiles) are not filtered.
- **Code the agent writes:** browser-use 1.0 drives the browser by writing small Python snippets and running them on this computer. Run the robot only on a machine and an account you are happy to let it use.
- **Human-like check:** it matches known patterns (`.click()`, setting `.value`, focusing a field by code, web requests from Python and so on). Unusual code can fool it, so `true` means "no shortcut found", not proof.
- **Cost:** it is read after the run, not during it. The step limit and the time limit are what keep the cost small. A run that costs more than the cost limit is marked `FAIL`. If browser-use does not know the model's price, the cost is "unknown" and the run is marked `FAIL` until you give prices in `.env`.
- **Pacing** knows only this robot's calls. Other programs using the same Google project count toward the same limit.
- **Time limit** covers the whole run, browser start and stop included.
- **Screenshots** exist only when the agent chose to take them. A run with none is not a failure.
