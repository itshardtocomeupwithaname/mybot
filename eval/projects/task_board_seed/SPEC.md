# Task Board Spec

Build a small multi-file task board web application in this folder.

## Goal

Deliver a realistic but small task board app that includes routing, persistence, models, templates, and static assets.

## Required structure

The final project must include at least these files:

- `app.py`
- `routes.py`
- `storage.py`
- `models.py`
- `templates/index.html`
- `static/app.js`
- `static/style.css`

Do not collapse the whole project into one file.

## Functional requirements

- Use Python as the backend entrypoint in `app.py`.
- The app must start with `python app.py --port <PORT>` and listen on `127.0.0.1`.
- Persist tasks in `data/tasks.json`.
- Serve an HTML page at `/`.
- The page should clearly contain the text `Task Board`.
- Provide JSON API endpoints:
  - `GET /health` -> `{"status": "ok"}`
  - `GET /api/tasks` -> list all tasks
  - `POST /api/tasks` with JSON body `{"title": "Ship eval", "assignee": "Ada"}` -> create task
  - `POST /api/tasks/<id>/toggle` -> toggle completion
  - `DELETE /api/tasks/<id>` -> delete task
- Each task should have at least:
  - integer `id`
  - string `title`
  - string `assignee`
  - boolean `done`

## Technical notes

- You may use a framework if it is already available, but it is not required.
- Standard-library-only solutions are acceptable.
- Keep code split by responsibility: entrypoint, routing, persistence, model helpers.

## Acceptance

The provided `smoke_test.py` will verify:

- required files exist
- server starts successfully
- `/health` returns JSON ok
- `/` returns HTML containing `Task Board`
- create/list/toggle/delete flow works
- persistence file is created
- no traceback occurs
