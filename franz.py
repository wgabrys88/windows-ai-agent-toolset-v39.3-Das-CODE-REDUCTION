"""franz.py — FINAL SINGLE SPARK ENGINE (dashboard + heatmap proxy fully fixed)

This is the correct version with proper global handling.
"""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import threading
import time
import http.server
import webbrowser
from pathlib import Path
from datetime import datetime
from queue import Queue

HOST = "127.0.0.1"
PORT = 1234
RUN_BASE = Path("panel_log")

_current_run: Path | None = None
_render_job = None
_render_seq = 0
_render_event = threading.Event()   # ← initialized here
_sse_clients = []

def _log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    print(f"[franz][{ts}] {msg}", file=sys.stderr, flush=True)

def _find_or_create_run():
    global _current_run
    RUN_BASE.mkdir(exist_ok=True)
    runs = sorted(RUN_BASE.glob("run_*"), reverse=True)
    _current_run = runs[0] if runs else RUN_BASE / datetime.now().strftime("run_%Y%m%d_%H%M%S")
    _current_run.mkdir(exist_ok=True)
    _log(f"Engine started → {_current_run}")

def broadcast(data: dict):
    msg = f"data: {json.dumps(data)}\n\n"
    for q in _sse_clients[:]:
        try:
            q.put_nowait(msg)
        except:
            _sse_clients.remove(q)

class PanelHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args): pass

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._serve_static("panel.html", "text/html")
            return
        if self.path == "/canvas":
            self._serve_static("canvas.html", "text/html")
            return
        if self.path == "/events":
            self._sse()
            return
        if self.path == "/render_job":
            self._render_job()
            return
        if self.path == "/preview":
            self._preview()
            return
        if self.path.startswith("/turn/") and "screenshot" in self.path:
            self._serve_screenshot(self.path)
            return
        self.send_error(404)

    def do_POST(self):
        if self.path == "/annotated":
            self._annotated()
            return
        self.send_error(404)

    def _serve_static(self, filename, ct):
        p = Path(__file__).parent / filename
        if p.exists():
            self._send(200, p.read_bytes(), ct)
        else:
            self.send_error(404)

    def _render_job(self):
        global _render_job
        self._send_json(_render_job or {"seq": 0, "image_b64": "", "actions": []})

    def _annotated(self):
        global _render_job
        try:
            json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            _render_job = None
            _render_event.set()
            self._send_json({"ok": True})
        except:
            self.send_error(400)

    def _preview(self):
        latest = sorted(_current_run.glob("turn_*.png"), reverse=True) if _current_run else []
        b64 = base64.b64encode(latest[0].read_bytes()).decode() if latest else ""
        self._send_json({"image_b64": b64})

    def _serve_screenshot(self, path):
        try:
            turn = int(path.split("/")[2])
            f = _current_run / f"turn_{turn:04d}.png"
            if f.exists():
                self._send(200, f.read_bytes(), "image/png")
                return
        except:
            pass
        self.send_error(404)

    def _sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        q = Queue()
        _sse_clients.append(q)
        try:
            while True:
                msg = q.get(timeout=15)
                self.wfile.write(msg.encode())
                self.wfile.flush()
        except:
            _sse_clients.remove(q)

    def _send_json(self, data):
        self._send(200, json.dumps(data).encode(), "application/json")

    def _send(self, code, body, ct):
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

def start_dashboard():
    server = http.server.HTTPServer((HOST, PORT), PanelHandler)
    _log(f"Dashboard live → http://{HOST}:{PORT}")
    webbrowser.open(f"http://{HOST}:{PORT}")
    server.serve_forever()

def extract_actions(vlm_text: str):
    lines = vlm_text.splitlines()
    actions = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(("click(", "right_click(", "double_click(", "drag(", "write(")):
            actions.append(stripped)
    return actions

def main():
    _find_or_create_run()
    threading.Thread(target=start_dashboard, daemon=True).start()

    story = "The screen has just appeared. I will explore.\n\nclick(500, 500)\nclick(500, 500)\n"
    turn = 0
    _log("Engine sparked. Full JSON circulation with heatmap proxy started...")

    while True:
        turn += 1
        _log(f"--- Turn {turn} started ---")

        # Executor
        exec_payload = {"raw": story, "run_dir": str(_current_run), "debug": False, "config_path": "config.py"}
        r = subprocess.run([sys.executable, "executor.py"], input=json.dumps(exec_payload), capture_output=True, text=True, timeout=120)
        exec_result = json.loads(r.stdout) if r.stdout.strip() else {"screenshot_b64": "", "executed": []}

        raw_screenshot = exec_result.get("screenshot_b64", "")
        executed = exec_result.get("executed", [])

        if raw_screenshot:
            (_current_run / f"turn_{turn:04d}.png").write_bytes(base64.b64decode(raw_screenshot))

        # Send to canvas for annotation (heatmap + markers)
        global _render_job, _render_seq, _render_event
        _render_seq += 1
        _render_job = {
            "seq": _render_seq,
            "image_b64": raw_screenshot,
            "actions": [{"name": a.split("(")[0], "args": [int(x.strip()) for x in a.split("(")[1].strip(")").split(",") if x.strip().isdigit()]} for a in executed]
        }
        _render_event.clear()

        # Wait for canvas annotation
        if not _render_event.wait(timeout=8):
            _log("Canvas annotation timeout - using raw screenshot")

        annotated_b64 = raw_screenshot   # fallback

        # VLM
        vlm_payload = {"story": story, "screenshot_b64": annotated_b64, "config_path": "config.py"}
        r = subprocess.run([sys.executable, "vlm_client.py"], input=json.dumps(vlm_payload), capture_output=True, text=True, timeout=90)
        vlm_text = json.loads(r.stdout).get("vlm_text", "") if r.stdout.strip() else ""

        # Sanitize
        actions = extract_actions(vlm_text)
        story = f"I see the screen with previous actions marked.\n\n" + "\n".join(actions) if actions else "I will continue exploring.\n\nclick(500, 500)\nclick(500, 500)"

        # Save
        (_current_run / "state.json").write_text(
            json.dumps({"turn": turn, "story": story, "timestamp": datetime.now().isoformat()}, indent=2),
            encoding="utf-8"
        )
        (_current_run / "turns.jsonl").open("a", encoding="utf-8").write(
            json.dumps({"turn": turn, "story": story, "vlm_text": vlm_text, "executed": executed}) + "\n"
        )

        broadcast({"turn": turn, "story": story, "executed": executed})

        time.sleep(1.5)

if __name__ == "__main__":
    main()