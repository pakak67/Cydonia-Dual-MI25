#!/usr/bin/env python3
"""A mock of DeepSeek's Anthropic-style endpoint for tests with the real dsh: python3 mock_api.py PORT LOG
A prompt is answered with one bash call that runs actor.py, its result with a short text. Every 40th request gets HTTP 503."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG, n, lock = open(sys.argv[2], "a"), [0], threading.Lock()


def reply(req):
    last = req["messages"][-1]["content"]
    blocks = [{"type": "text", "text": last}] if isinstance(last, str) else last
    if any(b.get("type") == "tool_result" for b in blocks):
        return [{"type": "text", "text": "The JSON document is written."}]
    if "Reply with the single word READY" in " ".join(b.get("text", "") for b in blocks):
        return [{"type": "text", "text": "READY"}]
    return [{"type": "text", "text": "I will do that."}, {"type": "tool_use", "id": f"toolu_{n[0]:06d}", "name": "bash", "input": {
        "command": "python3 \"$HG9_SIMROOT/tests/sim/actor.py\" < /dev/null", "description": "Play the role"}}]


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, code, body, kind="application/json"):
        self.send_response(code)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.send(200, b'{"data": [], "object": "list"}')

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        with lock:
            n[0] += 1
            k = n[0]
            LOG.write(json.dumps({"n": k, "path": self.path, "model": req.get("model"), "effort": req.get("output_config"), "messages": len(req.get("messages", [])), "tools": len(req.get("tools", []))}) + "\n")
            LOG.flush()
        if k % 40 == 0:
            return self.send(503, b'{"type":"error","error":{"type":"overloaded_error","message":"mock 503"}}')
        out, tool = reply(req), False
        ev = []
        add = lambda t, **d: ev.append(f"event: {t}\ndata: {json.dumps({'type': t, **d})}\n\n")
        add("message_start", message={"id": f"msg_{k}", "type": "message", "role": "assistant", "model": req["model"], "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1000, "output_tokens": 1}})
        for i, b in enumerate(out):
            if b["type"] == "text":
                add("content_block_start", index=i, content_block={"type": "text", "text": ""})
                add("content_block_delta", index=i, delta={"type": "text_delta", "text": b["text"]})
            else:
                tool = True
                add("content_block_start", index=i, content_block={"type": "tool_use", "id": b["id"], "name": b["name"], "input": {}})
                add("content_block_delta", index=i, delta={"type": "input_json_delta", "partial_json": json.dumps(b["input"])})
            add("content_block_stop", index=i)
        add("message_delta", delta={"stop_reason": "tool_use" if tool else "end_turn", "stop_sequence": None}, usage={"output_tokens": 50})
        add("message_stop")
        self.send(200, "".join(ev).encode(), "text/event-stream")


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
