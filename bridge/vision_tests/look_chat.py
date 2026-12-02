#!/usr/bin/env python3
"""Chat with a local vision model (VLM) about what the H2's head camera sees.

Each question you type is sent to Ollama together with the newest head-camera frame,
and the answer is printed word by word as it comes in. Run it on the Thor.

    python3 look_chat.py                      # head camera (sensor 0), qwen2.5vl:7b
    python3 look_chat.py --model gemma3:12b
    python3 look_chat.py --image cam0.jpg     # a fixed picture, no camera (for testing)

Chat commands: /clear (forget the conversation), /save (keep the last frame sent), /quit.

Read-only: it only reads the camera and asks Ollama; it never commands the robot.
No dependencies beyond Python's standard library, GStreamer and Ollama.
"""

import argparse
import base64
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
SENSOR_W, SENSOR_H = 2560, 1984  # the head camera's only mode
KEEP_MESSAGES = 12  # recent turns sent along (text only); older ones are dropped

SYSTEM = (
    "You are the eyes of a humanoid robot called Perceus. With each question you get the "
    "current picture from the robot's head camera, a wide fisheye lens, so straight lines near "
    "the edges look curved. Answer about what is in the picture, briefly and plainly. "
    "If you can't tell from the picture, say so instead of guessing."
)


class FrameGrabber:
    """Runs GStreamer in the background: head camera -> small JPEGs in a temp folder, a few per second."""

    def __init__(self, sensor, width, fps):
        height = round(width * SENSOR_H / SENSOR_W / 2) * 2  # keep the aspect ratio, even number
        self.folder = Path(tempfile.mkdtemp(prefix="look_chat_"))
        pipeline = (
            f"nvarguscamerasrc sensor-id={sensor} "
            f"! video/x-raw(memory:NVMM),width={SENSOR_W},height={SENSOR_H},framerate=30/1 "
            f"! nvvidconv ! video/x-raw,width={width},height={height},format=I420 "
            f"! videorate ! video/x-raw,framerate={fps}/1 "
            f"! jpegenc ! multifilesink location={self.folder}/frame%06d.jpg max-files=4"
        )
        self.process = subprocess.Popen(["gst-launch-1.0", "-q", "-e", *pipeline.split()],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)

    def wait_for_first_frame(self, timeout_s=15):
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                error = self.process.stderr.read().strip()
                raise RuntimeError(f"GStreamer stopped: {error[-500:] or 'no message'}")
            if self.latest() is not None:
                return
            time.sleep(0.2)
        raise RuntimeError("no frame after %d s: is the camera set up? (docs/cameras.md)" % timeout_s)

    def latest(self):
        """(path, jpeg bytes) of the newest complete frame, or None. The newest file may still be being written."""
        for path in sorted(self.folder.glob("frame*.jpg"), reverse=True):
            try:
                data = path.read_bytes()
            except FileNotFoundError:  # multifilesink just deleted it
                continue
            if data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"):  # JPEG start and end markers
                return path, data
        return None

    def running(self):
        return self.process.poll() is None

    def stop(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
        shutil.rmtree(self.folder, ignore_errors=True)


class FixedImage:
    """Stands in for the camera: always the same picture."""

    def __init__(self, path):
        self.path = Path(path)
        self.data = self.path.read_bytes()

    def wait_for_first_frame(self):
        pass

    def latest(self):
        return self.path, self.data

    def running(self):
        return True

    def stop(self):
        pass


class VisionChat:
    """The conversation with the Ollama model. Only the newest question carries a picture, to keep it fast."""

    def __init__(self, model, url, system=SYSTEM):
        self.model = model
        self.url = url
        self.system = system
        self.messages = []  # text only: {"role", "content"}
        self.think_off = True  # thinking models (qwen3-vl) would reason first: slow; dropped if the model refuses it

    def ask(self, question, jpeg):
        """Streams the answer to stdout. Returns (answer, seconds to first word, total seconds)."""
        try:
            return self._ask(question, jpeg)
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")
            if self.think_off and "think" in detail.lower():
                self.think_off = False  # this model doesn't think: ask again without the field
                return self._ask(question, jpeg)
            raise RuntimeError(f"Ollama error {e.code}: {detail[:300]}") from None

    def _ask(self, question, jpeg):
        latest = {"role": "user", "content": question, "images": [base64.b64encode(jpeg).decode()]}
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": self.system}] + self.messages[-KEEP_MESSAGES:] + [latest],
            "stream": True,
            "keep_alive": "30m",  # keep the model loaded between questions
            "options": {"num_ctx": 8192},
        }
        if self.think_off:
            body["think"] = False
        request = urllib.request.Request(self.url, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
        started = time.monotonic()
        first_word_s = None
        parts = []
        with urllib.request.urlopen(request, timeout=300) as response:
            for line in response:  # one JSON object per line while streaming
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if "error" in chunk:
                    raise RuntimeError(f"Ollama: {chunk['error']}")
                text = chunk.get("message", {}).get("content", "")
                if text:
                    if first_word_s is None:
                        first_word_s = time.monotonic() - started
                    parts.append(text)
                    print(text, end="", flush=True)
                if chunk.get("done"):
                    break
        print()
        answer = "".join(parts).strip()
        self.messages.append({"role": "user", "content": question})
        self.messages.append({"role": "assistant", "content": answer})
        return answer, first_word_s, time.monotonic() - started

    def clear(self):
        self.messages = []


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--model", default="qwen2.5vl:7b", help="Ollama vision model (default: %(default)s)")
    parser.add_argument("--image", help="use this picture instead of the camera (testing)")
    parser.add_argument("--sensor", type=int, default=0, help="head camera sensor id, 0 or 1 (default: %(default)s)")
    parser.add_argument("--width", type=int, default=1280,
                        help="frame width sent to the model; smaller = faster (default: %(default)s)")
    parser.add_argument("--fps", type=int, default=2, help="frames saved per second (default: %(default)s)")
    parser.add_argument("--url", default=OLLAMA_URL, help="Ollama chat URL (default: %(default)s)")
    args = parser.parse_args()

    camera = FixedImage(args.image) if args.image else FrameGrabber(args.sensor, args.width, args.fps)
    chat = VisionChat(args.model, args.url)
    try:
        print("Starting the camera..." if not args.image else f"Using {args.image}")
        camera.wait_for_first_frame()
        print(f"Ready. Model: {args.model}. Ask about what the robot sees. /clear /save /quit\n")
        last_sent = None
        while True:
            try:
                question = input("you> ").strip()
            except EOFError:
                break
            if not question:
                continue
            if question in ("/quit", "/bye", "/exit"):
                break
            if question == "/clear":
                chat.clear()
                print("(conversation forgotten)")
                continue
            if question == "/save":
                if last_sent is None:
                    print("(nothing sent yet)")
                else:
                    name = f"look_{time.strftime('%Y%m%d_%H%M%S')}.jpg"
                    Path(name).write_bytes(last_sent)
                    print(f"(saved the last frame sent as {name})")
                continue

            if not camera.running():
                print("(the camera stopped; restart the script)")
                break
            frame = camera.latest()
            if frame is None:
                print("(no frame yet, try again)")
                continue
            path, jpeg = frame
            age_s = time.time() - path.stat().st_mtime if not args.image else 0.0
            last_sent = jpeg

            print("robot> ", end="", flush=True)
            try:
                _, first_word_s, total_s = chat.ask(question, jpeg)
            except (RuntimeError, urllib.error.URLError, TimeoutError) as e:
                print(f"\n  ({e}; is Ollama running and the model pulled? `ollama list`)")
                continue
            first = f"{first_word_s:.1f}s" if first_word_s is not None else "-"
            print(f"  [frame {age_s:.1f}s old, {len(jpeg) // 1024} KB | first word {first}, total {total_s:.1f}s]\n")
    except KeyboardInterrupt:
        print()
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    finally:
        camera.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
