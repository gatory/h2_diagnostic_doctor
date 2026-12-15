"""The model-server brains against a fake HTTP server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from stages import OllamaBrain, VllmBrain


class FakeServer:
    """Answers with `respond(path, body) -> (status, data)` and keeps every request."""

    def __init__(self, respond):
        self.asked = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self._answer(None)

            def do_POST(self):
                self._answer(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

            def _answer(self, body):
                outer.asked.append((self.path, body))
                status, data = respond(self.path, body)
                payload = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


@pytest.fixture
def serve():
    servers = []

    def start(respond):
        servers.append(FakeServer(respond))
        return servers[-1]

    yield start
    for server in servers:
        server.http.shutdown()
        server.http.server_close()


def vllm(path, body):
    if path == "/v1/models":
        return 200, {"data": [{"id": "served-model"}]}
    return 200, {"choices": [{"message": {"role": "assistant", "content": "Ten minutes."}}]}


def test_vllm_asks_the_served_model_once_then_chats(serve):
    server = serve(vllm)
    brain = VllmBrain({"url": f"{server.url}/v1"})
    assert brain.reply("how long is the wait") == "Ten minutes."
    brain.reply("thanks")
    assert [path for path, _ in server.asked] == ["/v1/models", "/v1/chat/completions", "/v1/chat/completions"]
    body = server.asked[1][1]
    assert body["model"] == "served-model"
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert [m["role"] for m in server.asked[2][1]["messages"]] == ["system", "user", "assistant", "user"]


def test_vllm_named_model_is_not_looked_up(serve):
    server = serve(vllm)
    VllmBrain({"url": f"{server.url}/v1", "model": "mine"}).reply("hello")
    assert [path for path, _ in server.asked] == ["/v1/chat/completions"]
    assert server.asked[0][1]["model"] == "mine"


def test_forget_starts_fresh(serve):
    server = serve(vllm)
    brain = VllmBrain({"url": f"{server.url}/v1", "model": "mine"})
    brain.reply("hello")
    brain.forget()
    brain.reply("hi")
    assert len(server.asked[-1][1]["messages"]) == 2


def test_a_long_conversation_never_opens_with_the_assistant(serve):
    server = serve(vllm)
    brain = VllmBrain({"url": f"{server.url}/v1", "model": "mine", "keep_messages": 4})
    for _ in range(5):
        brain.reply("hello")
    assert [m["role"] for m in server.asked[-1][1]["messages"]] == ["system", "user", "assistant", "user"]


def test_server_error_is_spoken_and_not_remembered(serve, capsys):
    server = serve(lambda path, body: (500, {"error": "out of memory"}))
    brain = VllmBrain({"url": f"{server.url}/v1", "model": "mine"})
    assert brain.reply("hello") == "Sorry, something went wrong on my side."
    assert brain.messages == []
    assert "out of memory" in capsys.readouterr().out


@pytest.mark.parametrize("brain_class", [OllamaBrain, VllmBrain])
def test_server_not_running(brain_class):
    brain = brain_class({"url": "http://127.0.0.1:1", "model": "mine"})
    assert brain.reply("hello") == "My brain isn't running."
    assert brain.messages == []


def test_ollama_model_without_thinking_is_asked_again_without_the_field(serve):
    def respond(path, body):
        if "think" in body:
            return 400, {"error": "this model does not support thinking"}
        return 200, {"message": {"content": "Hi."}}

    server = serve(respond)
    brain = OllamaBrain({"url": server.url, "model": "mine"})
    assert brain.reply("hello") == "Hi."
    assert brain.reply("again") == "Hi."
    assert ["think" in body for _, body in server.asked] == [True, False, False]


def test_other_ollama_errors_are_shown(serve, capsys):
    server = serve(lambda path, body: (404, {"error": "model not found"}))
    assert OllamaBrain({"url": server.url, "model": "mine"}).reply("hello").startswith("Sorry")
    assert "model not found" in capsys.readouterr().out


@pytest.mark.parametrize("status", [200, 500])
def test_forgetting_while_the_model_answers_keeps_nothing(serve, status):
    def respond(path, body):
        brain.forget()
        return status, vllm(path, body)[1]

    server = serve(respond)
    brain = VllmBrain({"url": f"{server.url}/v1", "model": "mine"})
    brain.reply("my tooth hurts")
    assert brain.messages == []
