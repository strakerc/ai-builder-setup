"""A stand-in for the model behind Claude Code and Codex, on this machine only.

Both tools can be pointed at another address for their model. This serves the
two APIs they speak (Anthropic's Messages, OpenAI's Responses), keeps every
request so a test can read what the model was told, and answers with whatever
the test scripted. It costs nothing and needs no sign-in.
"""

from __future__ import annotations

import gzip
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class StandInModel:
    """Use as a context manager. calls are the tool calls Claude Code is told to make,
    one a turn, as (tool name, input); after them it answers "Done."."""

    def __init__(self, calls: list[tuple[str, dict]] = ()):
        self.calls = list(calls)
        self.requests: list[dict] = []
        self.lock = threading.Lock()
        model = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                path = self.path.split("?")[0]
                request = json.loads(body or b"{}")
                if path == "/v1/messages":
                    self.stream(model.claude(request))
                elif path == "/v1/responses":
                    self.stream(model.codex(request))
                else:
                    self.send_error(404)

            def do_GET(self):
                self.send_error(404)

            def do_HEAD(self):
                self.send_error(404)

            def stream(self, events: list[dict]):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                for e in events:
                    self.wfile.write(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode())

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self) -> StandInModel:
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()

    def claude(self, request: dict) -> list[dict]:
        call = None
        with self.lock:
            self.requests.append(request)
            # Claude Code also sends side requests, such as one for a title; those offer no tools.
            if self.calls and request.get("tools"):
                call = self.calls.pop(0)
            number = len(self.requests)
        if call:
            block = {"type": "tool_use", "id": f"toolu_{number}", "name": call[0], "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(call[1])}
        else:
            block, delta = {"type": "text", "text": ""}, {"type": "text_delta", "text": "Done."}
        return [
            {"type": "message_start", "message": {
                "id": f"msg_{number}", "type": "message", "role": "assistant", "content": [],
                "model": request.get("model"), "stop_reason": None, "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1}}},
            {"type": "content_block_start", "index": 0, "content_block": block},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": "tool_use" if call else "end_turn",
                                                "stop_sequence": None}, "usage": {"output_tokens": 1}},
            {"type": "message_stop"},
        ]

    def codex(self, request: dict) -> list[dict]:
        with self.lock:
            self.requests.append(request)
        item = {"type": "message", "id": "msg_1", "role": "assistant", "status": "completed",
                "content": [{"type": "output_text", "text": "Done.", "annotations": []}]}
        usage = {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2,
                 "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}}
        return [
            {"type": "response.created", "response": {"id": "resp_1"}},
            {"type": "response.output_item.done", "output_index": 0, "item": item},
            {"type": "response.completed", "response": {"id": "resp_1", "status": "completed",
                                                        "output": [item], "usage": usage}},
        ]


def texts(value) -> str:
    """Every piece of text in a request or part of one, joined, with LF line endings."""
    found = []

    def walk(v):
        if isinstance(v, str):
            found.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(value)
    return "\n".join(found).replace("\r\n", "\n")


def tool_results(requests: list[dict]) -> dict[str, dict]:
    """The result Claude Code sent back for each tool call, by the call's id."""
    return {b["tool_use_id"]: b for r in requests for m in r.get("messages", [])
            if isinstance(m.get("content"), list) for b in m["content"] if b.get("type") == "tool_result"}
