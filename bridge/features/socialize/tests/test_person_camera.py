"""The camera eyes against a fake relay (no detector model needed), plus the real detector if it's installed."""

import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import person_camera
from machine import PersonLost, PersonSeen
from person_camera import CameraEyes, PersonDetector, jpeg_frames


class FakeRelay:
    def __init__(self, pictures, port=0):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                for picture in pictures:
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n%s\r\n"
                                     % (len(picture), picture))

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.port = self.http.server_port
        self.url = f"http://127.0.0.1:{self.port}/head/0"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self):
        self.http.shutdown()
        self.http.server_close()


class FakeDetector:
    """The picture's bytes are the height."""

    def tallest_person(self, jpeg):
        return float(jpeg)


@pytest.fixture
def eyes(monkeypatch):
    monkeypatch.setattr(person_camera, "PersonDetector", FakeDetector)
    monkeypatch.setattr(person_camera, "RETRY_S", 0.1)
    return lambda url: CameraEyes({"url": url, "near_height": 0.5, "every_s": 0.0}, None)


def test_frames_are_split_even_with_newlines_inside():
    relay = FakeRelay([b"a\r\n--frame\r\nb", b"second"])
    frames = jpeg_frames(relay.url)
    assert [next(frames), next(frames)] == [b"a\r\n--frame\r\nb", b"second"]
    with pytest.raises(OSError, match="ended"):
        next(frames)
    relay.close()


def test_a_person_in_the_stream_is_reported_once(eyes):
    relay, events = FakeRelay([b"0.0", b"0.1", b"0.9", b"0.9"]), queue.Queue()
    eyes(relay.url).start(events.put)
    assert events.get(timeout=3) == PersonSeen()
    with pytest.raises(queue.Empty):  # the stream ends and is reopened meanwhile: still the same person
        events.get(timeout=0.3)
    relay.close()


def test_camera_down_is_said_once_and_retried(eyes, capsys):
    relay = FakeRelay([])
    port, url = relay.port, relay.url
    relay.close()
    events = queue.Queue()
    eyes(url).start(events.put)
    with pytest.raises(queue.Empty):
        events.get(timeout=0.5)
    assert capsys.readouterr().out.count("no camera at") == 1
    relay = FakeRelay([b"0.9"], port)
    assert events.get(timeout=3) == PersonSeen()
    relay.close()


def test_the_real_detector_sees_nobody_in_a_grey_picture():
    pytest.importorskip("onnxruntime")
    image = pytest.importorskip("PIL.Image")
    if not person_camera.MODEL_PATH.exists():
        pytest.skip("model not downloaded")
    import io
    jpeg = io.BytesIO()
    image.new("RGB", (640, 496), "grey").save(jpeg, "JPEG")
    assert PersonDetector().tallest_person(jpeg.getvalue()) == 0.0
