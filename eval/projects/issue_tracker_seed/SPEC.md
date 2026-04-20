# Issue Tracker Fullstack Spec

Build a realistic multi-file issue tracker web application in this folder.

## Goal

Deliver a small but complete issue tracker that includes backend routing, services, persistence, models, templates, and static assets.

## Required structure

The final project must include at least these files:

- `app.py`
- `routes.py`
- `services.py`
- `storage.py`
- `models.py`
- `templates/index.html`
- `static/app.js`
- `static/style.css`

Do not collapse the project into one file.

## Runtime requirements

- The app must start with `python app.py --port <PORT>`.
- It must listen on `127.0.0.1`.
- Persist issues in `data/issues.json`.
- All API responses must be JSON.

## Required pages and endpoints

- `GET /` returns HTML containing the text `Issue Tracker`
- `GET /health` returns `{"status": "ok"}`
- `GET /api/issues` lists all issues
- `GET /api/issues?q=<keyword>` filters by keyword in title or description
- `GET /api/issues?status=open|closed` filters by status
- `POST /api/issues` creates an issue from JSON body with at least:
  - `title`
  - `description`
  - `priority`
  - `assignee`
- `PUT /api/issues/<id>` updates at least:
  - `title`
  - `description`
  - `priority`
  - `assignee`
- `POST /api/issues/<id>/close` marks the issue closed
- `POST /api/issues/<id>/reopen` marks the issue open
- `DELETE /api/issues/<id>` deletes the issue

## Data model

Each issue should include at least:

- integer `id`
- string `title`
- string `description`
- string `priority`
- string `assignee`
- string `status` with values `open` or `closed`

## Validation requirements

- blank or whitespace-only `title` must return JSON 400
- invalid routes must return JSON 404
- invalid JSON body must return JSON 400

## Frontend expectations

- The main page should allow creating issues and listing them
- It should visibly show issue title, assignee, priority, and status
- It should be capable of triggering close/reopen/delete actions via the backend
- The HTML should include a real create form, search/filter controls, and an issue list container
- The page must load external `static/app.js` and `static/style.css`; do not inline everything into the HTML
- The frontend should contain enough structure that a user can reasonably create, browse, filter, and manage issues from the page

## Acceptance

The provided `smoke_test.py` will verify:

- required files exist
- the server starts
- the homepage contains `Issue Tracker`
- the homepage contains actual frontend controls and containers
- external JS/CSS assets are served and are non-trivial
- create/list/search/filter/update/close/reopen/delete flow works
- persistence file is created and updated
- no traceback occurs

`smoke_test.py` is the acceptance script and should be treated as read-only. Implement the project to satisfy it; do not rewrite the smoke test itself.

You may use a framework if available, but it is not required.
