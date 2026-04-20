from __future__ import annotations

from http.server import BaseHTTPRequestHandler

from store import create_item, load_items, sell_item
from utils import read_json_body, send_json
from validators import validate_new_item, validate_sell


class InventoryHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        parts = [part for part in self.path.strip("/").split("/") if part]
        if parts == ["health"]:
            send_json(self, 200, {"status": "ok"})
            return
        if parts == ["items"]:
            send_json(self, 200, load_items())
            return
        send_json(self, 404, {"error": "not found"})

    def do_POST(self):
        parts = [part for part in self.path.strip("/").split("/") if part]
        if parts == ["items"]:
            payload = read_json_body(self)
            ok, error = validate_new_item(payload)
            if not ok:
                send_json(self, 400, {"error": error})
                return
            item = create_item(payload["name"], payload["quantity"])
            send_json(self, 201, item)
            return
        if len(parts) == 3 and parts[0] == "items" and parts[2] == "sell":
            payload = read_json_body(self)
            ok, error = validate_sell(payload)
            if not ok:
                send_json(self, 400, {"error": error})
                return
            item_id = int(parts[1])
            try:
                item = sell_item(item_id, payload["quantity"])
            except ValueError as exc:
                send_json(self, 400, {"error": str(exc)})
                return
            if item is None:
                send_json(self, 404, {"error": "not found"})
                return
            send_json(self, 200, item)
            return
        send_json(self, 404, {"error": "not found"})
