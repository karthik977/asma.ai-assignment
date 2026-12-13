"""Minimal client for a local Ollama server (standard library only)."""
import json
import os
import urllib.request
from urllib.parse import urlparse


class Ollama:
    def __init__(self, model, url=None):
        self.model = model
        self.url = (url or os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")).rstrip("/")
        # Hardware details stay on this machine, so remote endpoints are refused.
        if urlparse(self.url).hostname not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("only a local model server is allowed")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def chat(self, messages, tools):
        body = json.dumps({"model": self.model, "messages": messages, "tools": tools,
                           "stream": False, "options": {"temperature": 0}}).encode()
        req = urllib.request.Request(self.url + "/api/chat", body, {"Content-Type": "application/json"})
        with self.opener.open(req, timeout=120) as resp:
            return json.load(resp)["message"]
