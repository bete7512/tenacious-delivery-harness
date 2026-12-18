"""Tiny MCP-over-HTTP client (JSON-RPC POST, handles JSON or SSE answers)."""
import json, itertools, urllib.request, ssl, os

_ids = itertools.count(1)
_CA = os.path.expanduser("~/.ccr/ca-bundle.crt")
_ctx = ssl.create_default_context(cafile=_CA) if os.path.exists(_CA) else ssl.create_default_context()


class MCPError(Exception):
    pass


def _post(url, token, payload, timeout, session=None):
    data = json.dumps(payload).encode()
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
         "Authorization": "Bearer " + token}
    if session:
        h["Mcp-Session-Id"] = session
    req = urllib.request.Request(url, data=data, headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:
        sid = r.headers.get("Mcp-Session-Id")
        body = r.read().decode()
        ctype = r.headers.get("Content-Type", "")
    if "event-stream" in ctype:
        msg = None
        for line in body.splitlines():
            if line.startswith("data:"):
                try:
                    m = json.loads(line[5:].strip())
                    if "result" in m or "error" in m:
                        msg = m
                except Exception:
                    pass
        return msg, sid
    return (json.loads(body) if body.strip() else None), sid


class Client:
    def __init__(self, url, token):
        self.url, self.token, self.session = url, token, None
        self._init()

    def _init(self):
        try:
            m, sid = _post(self.url, self.token, {"jsonrpc": "2.0", "id": next(_ids), "method": "initialize",
                           "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                      "clientInfo": {"name": "bete-harness", "version": "1.0"}}}, 30)
            self.session = sid
            if sid:
                try:
                    _post(self.url, self.token, {"jsonrpc": "2.0", "method": "notifications/initialized"}, 15, sid)
                except Exception:
                    pass
        except Exception:
            self.session = None

    def list_tools(self):
        m, _ = _post(self.url, self.token, {"jsonrpc": "2.0", "id": next(_ids), "method": "tools/list"}, 30, self.session)
        return m["result"]["tools"]

    def call(self, tool, args=None, timeout=60, raw=False):
        m, _ = _post(self.url, self.token, {"jsonrpc": "2.0", "id": next(_ids), "method": "tools/call",
                     "params": {"name": tool, "arguments": args or {}}}, timeout, self.session)
        if m is None:
            raise MCPError("no answer")
        if "error" in m:
            raise MCPError(json.dumps(m["error"]))
        res = m["result"]
        if raw:
            return res
        if res.get("structuredContent") is not None:
            out = res["structuredContent"]
        else:
            txt = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
            try:
                out = json.loads(txt)
            except Exception:
                out = {"text": txt}
        if res.get("isError"):
            raise MCPError(json.dumps(out)[:2000])
        return out
