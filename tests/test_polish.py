import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from quipkey.config import DEFAULT_CONFIG
from quipkey.polish import PolishError, check_local, list_models, polish


class FakeServer:
    """A tiny OpenAI-compatible server on localhost that answers with `reply`."""

    def __init__(self, reply="Hello, world.", models=("nomic-embed-text", "llama3.2:3b")):
        self.reply, self.models, self.requests = reply, models, []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, body):
                data = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self._send({"data": [{"id": m} for m in outer.models]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(body)
                self._send({"choices": [{"message": {"content": outer.reply}}]})

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}/v1"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


@pytest.fixture
def server():
    s = FakeServer()
    yield s
    s.close()


def cfg(url, **kw):
    return {**DEFAULT_CONFIG, "polish_url": url, **kw}


def test_list_models_skips_embeddings(server):
    assert list_models(server.url) == ["llama3.2:3b"]


def test_polish_uses_first_model_and_sends_text(server):
    assert polish("hello there world", cfg(server.url)) == "Hello, world."
    req = server.requests[-1]
    assert req["model"] == "llama3.2:3b"
    assert req["temperature"] == 0
    assert req["messages"][-1]["content"] == "<dictation>\nhello there world\n</dictation>"


def test_localhost_goes_to_ipv4(server):
    url = server.url.replace("127.0.0.1", "localhost")
    assert polish("hello there world", cfg(url)) == "Hello, world."


def test_polish_strips_thinking_and_quotes(server):
    server.reply = "<think>hmm</think>\n“Hello, world’s end.”"
    assert polish("hello there world", cfg(server.url, polish_model="qwen3")) == "Hello, world's end."
    assert server.requests[-1]["model"] == "qwen3"


def test_polish_rejects_an_answer_instead_of_a_cleanup(server):
    server.reply = "Sure! Here is a poem about the sea. " * 10
    with pytest.raises(PolishError):
        polish("write me a poem about the sea", cfg(server.url))


def test_short_text_is_left_alone(server):
    assert polish("okay thanks", cfg(server.url)) == "okay thanks"
    assert server.requests == []


def test_no_server():
    with pytest.raises(PolishError):
        polish("hello there world",cfg("http://127.0.0.1:9/v1", polish_timeout=2))


def test_only_local_addresses():
    for url in ("http://localhost:11434/v1", "http://127.0.0.1:1234/v1", "http://[::1]:8080/v1",
                "http://192.168.1.20:11434/v1", "http://10.0.0.5/v1", "http://100.101.102.103/v1"):
        check_local(url)
    for url in ("https://openrouter.ai/api/v1", "http://8.8.8.8/v1", "ftp://localhost/v1",
                "not a url", "http://localhost:99999/v1"):
        with pytest.raises(PolishError):
            check_local(url)
