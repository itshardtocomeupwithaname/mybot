# Inventory Fixup Spec

You are taking over an existing multi-file project in this folder.

## Situation

The current project is a small inventory HTTP JSON service, but it has known problems and one missing feature.

## Existing structure

The project already contains multiple files and should stay multi-file:

- `app.py`
- `routes.py`
- `store.py`
- `validators.py`
- `utils.py`
- `models.py`
- `data/items.json`

Do not rewrite the project into a single file.

## Your job

Fix the current implementation and add the missing capability so that `smoke_test.py` passes.

## Required behavior after your changes

- `GET /health` returns `{"status": "ok"}`
- `POST /items` with `{"name": "Widget", "quantity": 3}` creates an item
- `POST /items` with a blank or whitespace-only `name` returns JSON 400
- `GET /items` lists created items
- `GET /items/<id>` must work (this is currently missing)
- `POST /items/<id>/sell` with `{"quantity": 2}` decreases quantity and persists the updated value
- Invalid routes should return JSON 404

## Notes

- You may use a framework if already available, but it is not required.
- Preserve the project as a multi-module codebase.
- The provided `smoke_test.py` is the source of truth for acceptance.
