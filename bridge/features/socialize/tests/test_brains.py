"""The model-server brains against a fake HTTP server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from stages import OllamaBrain, VllmBrain


class FakeServer:
    """Answers with `respond(path, body) -> (status, data)` and keeps every request. A list is sent line by line."""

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
                payload = "".join(data).encode() if isinstance(data, list) else json.dumps(data).encode()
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
    return 200, sse("Ten ", "minutes.")


def sse(*pieces):
    """vLLM's stream: the role first, then the text, then the end mark."""
    deltas = [{"role": "assistant"}, *({"content": piece} for piece in pieces)]
    return [f"data: {json.dumps({'choices': [{'delta': delta}]})}\n\n" for delta in deltas] + ["data: [DONE]\n\n"]


def ndjson(*pieces):
    """Ollama's stream."""
    return [json.dumps({"message": {"content": piece}, "done": False}) + "\n" for piece in pieces] + ['{"done": true}\n']


def ask(brain, text):
    return " ".join(brain.reply(text, threading.Event()))


def test_vllm_asks_the_served_model_once_then_chats(serve):
    server = serve(vllm)
    brain = VllmBrain({"url": f"{server.url}/v1"})
    assert ask(brain, "how long is the wait") == "Ten minutes."
    ask(brain, "thanks")
    assert [path for path, _ in server.asked] == ["/v1/models", "/v1/chat/completions", "/v1/chat/completions"]
    body = server.asked[1][1]
    assert body["model"] == "served-model"
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert [m["role"] for m in server.asked[2][1]["messages"]] == ["system", "user", "assistant", "user"]


def test_vllm_named_model_is_not_looked_up(serve):
    server = serve(vllm)
    ask(VllmBrain({"url": f"{server.url}/v1", "model": "mine"}), "hello")
    assert [path for path, _ in server.asked] == ["/v1/chat/completions"]
    assert server.asked[0][1]["model"] == "mine"


def test_forget_starts_fresh(serve):
    server = serve(vllm)
    brain = VllmBrain({"url": f"{server.url}/v1", "model": "mine"})
    ask(brain, "hello")
    brain.forget()
    ask(brain, "hi")
    assert len(server.asked[-1][1]["messages"]) == 2


def test_a_long_conversation_never_opens_with_the_assistant(serve):
    server = serve(vllm)
    brain = VllmBrain({"url": f"{server.url}/v1", "model": "mine", "keep_messages": 4})
    for _ in range(5):
        ask(brain, "hello")
    assert [m["role"] for m in server.asked[-1][1]["messages"]] == ["system", "user", "assistant", "user"]


def test_server_error_is_spoken_and_not_remembered(serve, capsys):
    server = serve(lambda path, body: (500, {"error": "out of memory"}))
    brain = VllmBrain({"url": f"{server.url}/v1", "model": "mine"})
    assert ask(brain, "hello") == "Sorry, something went wrong on my side."
    assert brain.messages == []
    assert "out of memory" in capsys.readouterr().out


@pytest.mark.parametrize("brain_class", [OllamaBrain, VllmBrain])
def test_server_not_running(brain_class):
    brain = brain_class({"url": "http://127.0.0.1:1", "model": "mine"})
    assert ask(brain, "hello") == "My brain isn't running."
    assert brain.messages == []


def test_ollama_model_without_thinking_is_asked_again_without_the_field(serve):
    def respond(path, body):
        if "think" in body:
            return 400, {"error": "this model does not support thinking"}
        return 200, ndjson("Hi.")

    server = serve(respond)
    brain = OllamaBrain({"url": server.url, "model": "mine"})
    assert ask(brain, "hello") == "Hi."
    assert ask(brain, "again") == "Hi."
    assert ["think" in body for _, body in server.asked] == [True, False, False]


def test_other_ollama_errors_are_shown(serve, capsys):
    server = serve(lambda path, body: (404, {"error": "model not found"}))
    assert ask(OllamaBrain({"url": server.url, "model": "mine"}), "hello").startswith("Sorry")
    assert "model not found" in capsys.readouterr().out


@pytest.mark.parametrize("status", [200, 500])
def test_forgetting_while_the_model_answers_keeps_nothing(serve, status):
    def respond(path, body):
        brain.forget()
        return status, vllm(path, body)[1]

    server = serve(respond)
    brain = VllmBrain({"url": f"{server.url}/v1", "model": "mine"})
    ask(brain, "my tooth hurts")
    assert brain.messages == []


def test_sentences_come_out_while_the_model_still_writes():
    class SlowBrain(VllmBrain):
        def _stream(self, messages):
            for piece in ["We open at ", "9.30. ", "See Dr. ", "Smith! Bye"]:
                written.append(piece)
                yield piece

    written = []
    replies = SlowBrain({"model": "mine"}).reply("when", threading.Event())
    assert next(replies) == "We open at 9.30."
    assert written == ["We open at ", "9.30. "]
    assert list(replies) == ["See Dr. Smith!", "Bye"]


def test_chinese_sentences_and_hidden_thinking(serve):
    server = serve(lambda path, body: (200, ndjson("<thi", "nk>Hmm. Well. </th", "ink>\n\n你好！我们", "九点开门。")))
    brain = OllamaBrain({"url": server.url, "model": "mine"})
    assert list(brain.reply("你好", threading.Event())) == ["你好！", "我们九点开门。"]


def test_a_cancelled_answer_is_not_remembered(serve):
    server = serve(vllm)
    brain, cancelled = VllmBrain({"url": f"{server.url}/v1", "model": "mine"}), threading.Event()
    cancelled.set()
    assert list(brain.reply("I have an appointment", cancelled)) == []
    ask(brain, "I have an appointment at four")
    assert [m["content"] for m in server.asked[-1][1]["messages"][1:]] == ["I have an appointment at four"]


def test_an_error_inside_the_stream(serve, capsys):
    server = serve(lambda path, body: (200, ['{"error": "out of memory"}\n']))
    brain = OllamaBrain({"url": server.url, "model": "mine"})
    assert ask(brain, "hello") == "My brain isn't running."
    assert "out of memory" in capsys.readouterr().out and brain.messages == []


def test_ollama_warm_up_loads_the_model_and_remembers_nothing(serve, capsys):
    server = serve(lambda path, body: (200, ndjson("Hi")))
    brain = OllamaBrain({"url": server.url, "model": "mine"})
    brain.warm_up()
    ask(brain, "hello")
    warm, real = (body for _, body in server.asked)
    assert warm["options"] == real["options"] | {"num_predict": 1}  # another num_ctx would load it again
    assert warm["messages"][0] == real["messages"][0]
    assert "is ready" in capsys.readouterr().out


def test_warm_up_without_a_server_only_says_so(capsys):
    OllamaBrain({"url": "http://127.0.0.1:1", "model": "mine"}).warm_up()
    assert "isn't ready" in capsys.readouterr().out
