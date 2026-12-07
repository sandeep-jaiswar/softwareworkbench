"""Serve the SoftwareWorkbench-powered Chrome Dino game locally.

Run from the repository root with:
    python examples/chrome_dino_game.py
Then open http://127.0.0.1:8765.
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from softwareworkbench import Decision, EventLog, SoftwareWorkbench  # noqa: E402
from softwareworkbench.tools import ToolSpec  # noqa: E402


class DinoPolicy:
    """Turn browser telemetry into a small, typed Workbench action."""

    def decide(self, state):
        if "output" in state.facts:
            return Decision("finish", {}, "Telemetry was recorded.", "dino-policy-v1")
        event = state.facts.get("event", "checkpoint")
        if event == "decision":
            distance = state.facts.get("obstacle_distance", 999)
            height = state.facts.get("obstacle_height", 0)
            grounded = state.facts.get("grounded", False)
            # A jump takes time to reach its apex. Use a generous look-ahead
            # window so a browser/network round trip does not consume it.
            jump_window = 205 if height > 42 else 175
            should_jump = grounded and distance < jump_window
            action = "game.jump" if should_jump else "game.stall"
            command = "jump" if should_jump else "stall"
            return Decision("tool", {"name": action, "arguments": {
                "event": event, "command": command,
                "obstacle_distance": distance, "obstacle_height": height,
                "grounded": grounded, "score": state.facts.get("score", 0),
                "distance": state.facts.get("distance", 0),
                "speed": state.facts.get("speed", 0),
            }}, f"The next obstacle is {distance}px away; {command}.", "dino-policy-v1")
        if event == "start":
            return Decision("tool", {"name": "game.start", "arguments": state.facts},
                            "Record a new Dino run.", "dino-policy-v1")
        if event == "checkpoint":
            return Decision("tool", {"name": "game.checkpoint", "arguments": state.facts},
                            "Record progress and keep the run observable.", "dino-policy-v1")
        if event == "game_over":
            return Decision("tool", {"name": "game.game_over", "arguments": state.facts},
                            "Record the final score and distance.", "dino-policy-v1")
        return Decision("finish", {}, "No game action is required.", "dino-policy-v1")


class DinoProvider:
    def implement(self, decision):
        return {"accepted": True, "action": decision.action, "arguments": decision.arguments}


def build_workbench() -> SoftwareWorkbench:
    workbench = SoftwareWorkbench(
        DinoProvider(),
        engine=DinoPolicy(),
        log=EventLog(),
        model_name="local-dino-runtime",
        policy_version="dino-policy-v1",
        enforce_policy_version=True,
        allowed_tools=("game.start", "game.checkpoint", "game.game_over", "game.jump", "game.stall"),
        include_semantic_tools=False,
    )
    telemetry_schema = {"type": "object", "properties": {
        "event": {"type": "string"}, "score": {"type": "integer"},
        "distance": {"type": "integer"}, "speed": {"type": "number"},
    }, "required": ["event", "score", "distance", "speed"]}
    telemetry_schema = {"type": "object", "properties": {
        "event": {"type": "string"}, "command": {"type": "string"},
        "score": {"type": "integer"}, "distance": {"type": "integer"},
        "speed": {"type": "number"}, "obstacle_distance": {"type": "number"},
        "obstacle_height": {"type": "number"}, "grounded": {"type": "boolean"},
        "vertical_velocity": {"type": "number"},
    }, "required": ["event"]}
    for name in ("game.start", "game.checkpoint", "game.game_over", "game.jump", "game.stall"):
        workbench.register_tool(ToolSpec(
            name, f"Record or apply {name.split('.')[-1]} decision.", telemetry_schema,
            lambda arguments, tool=name: {"recorded": tool, "command": tool.split(".")[-1], **arguments},
        ))
    return workbench


WORKBENCH = build_workbench()
PAGE = Path(__file__).with_name("chrome_dino_game.html")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            body = PAGE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self):
        if self.path != "/api/telemetry":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
            state = WORKBENCH.run("Power the Dino game", initial_facts=payload)
            response = {
                "ok": state.completed,
                "facts": state.facts,
                "command": state.facts.get("output", {}).get("command"),
                "events": len(WORKBENCH.log.all()),
            }
            encoded = json.dumps(response).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)
        except (ValueError, TypeError, KeyError) as exc:
            self.send_error(400, str(exc))

    def log_message(self, format, *args):
        print(f"[server] {format % args}")


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    print("Chrome Dino + SoftwareWorkbench: http://127.0.0.1:8765")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        server.server_close()
