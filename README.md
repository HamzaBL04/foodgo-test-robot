# FoodGO test robot

A browser agent that uses [FoodGO](../foodgo) like a real person and tells us whether it works.
FoodGO is **read only** here: the robot runs it, never edits it.

## The rules

- **Success is decided by the FoodGO database**, never by what the agent says.
- Every run has a **step limit, a time limit and a cost limit**.
- Every run saves its steps, screenshots, time and cost in `runs/<run id>/`.
- Some goals are **impossible on purpose** (for example ordering from Kram Snack after 10:30). For those, the right result is that the agent says it cannot be done, and the database shows no new order.
- The browser may only open `http://localhost:3001`.

## Setup (Windows)

Needs Python 3.11+, Node 22.14+ and Chrome.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env      # then open .env and put your Google Gemini key in it
cd ..\foodgo
npm ci                      # not "npm install": keeps FoodGO's lockfile untouched
```

## Run

```powershell
.venv\Scripts\python -m pytest              # judge tests (no AI, no key needed)
.venv\Scripts\python -m robot order_dar_lella   # step 1 goal, needs the key
```

## Honest limits

- The browser lock stops **page navigation** to anything but FoodGO. Images and background requests (for example map tiles) are not blocked.
- The agent writes and runs small Python snippets to drive the browser, so run this only on a machine you trust.
- Cost is checked after each model call and the run is stopped when the limit is passed, but the model call that crosses the limit is still paid for.
