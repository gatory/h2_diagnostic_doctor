"""The H2's voice service, opened once and shared by every robot stage: speaker (TtsMaker), light strip,
rt/audio_msg (recognised speech + play state), and the remote's buttons (read only). From voice/chat.py's Robot. Only opened if a stage needs it."""

import json
import threading
import time
from collections.abc import Callable

from h2_bridge.robot.remote import decode_remote

APP_NAME = "h2_doctor_socialize"
SILENCE = bytes(6400)  # 0.2 s of the PCM PlayStream wants: 16 kHz, mono, 16-bit
SPEECH_START_S = 3.0  # TtsMaker answers before the sound starts; play_state follows within this
GOES_QUIET_S = 1.0


class H2Audio:
    def __init__(self, interface: str):
        from unitree_sdk2py.core.channel import ChannelFactoryInitialize, ChannelSubscriber
        from unitree_sdk2py.g1.audio.g1_audio_api import ROBOT_API_ID_AUDIO_STOP_PLAY, ROBOT_API_ID_AUDIO_TTS
        from unitree_sdk2py.g1.audio.g1_audio_client import AudioClient
        from unitree_sdk2py.idl.std_msgs.msg.dds_ import String_

        ChannelFactoryInitialize(0, interface)
        self.client = AudioClient()
        self.client.SetTimeout(10.0)
        self.client.Init()
        self._tts_api = ROBOT_API_ID_AUDIO_TTS
        self._stop_play_api = ROBOT_API_ID_AUDIO_STOP_PLAY
        self._tts_index = 0

        self.speaking = threading.Event()  # the speaker is playing (play_state 1)
        self.streaming = threading.Event()  # we are playing our own sound; play_state may not say so
        self.stopped_at = 0.0  # monotonic time the speaker last stopped
        self._text_listeners: list[Callable[[float, str, str], None]] = []
        self._sub = ChannelSubscriber("rt/audio_msg", String_)
        self._sub.Init(self._on_audio_msg, 10)

        code, data = self.client.GetVolume()
        if code != 0:
            raise RuntimeError(f"the voice service didn't answer (GetVolume error {code}); check the interface")
        print(f"voice service ok, volume {data}")

    def on_text(self, listener: Callable[[float, str, str], None]) -> None:
        """listener(monotonic time, text, language) for every utterance Unitree's ASR recognises."""
        self._text_listeners.append(listener)

    def on_buttons(self, listener: Callable[[tuple[str, ...]], None]) -> None:
        """listener(buttons held) about 20 times a second; () while no remote is connected."""
        from unitree_sdk2py.core.channel import ChannelSubscriber
        from unitree_sdk2py.idl.unitree_hg.msg.dds_ import LowState_

        def on_lowstate(msg) -> None:
            remote = decode_remote(msg.wireless_remote)
            listener(remote.buttons if remote.connected else ())

        self._remote_sub = ChannelSubscriber("rt/lf/lowstate", LowState_)
        self._remote_sub.Init(on_lowstate, 10)

    def _on_audio_msg(self, msg) -> None:
        try:
            d = json.loads(msg.data)
        except (ValueError, TypeError):
            return
        if "play_state" in d:
            if d["play_state"] == 1:
                self.speaking.set()
            else:
                self.speaking.clear()
                self.stopped_at = time.monotonic()
        elif d.get("text"):
            # One message per utterance; is_final is always false on the H2 (measured 2026-12-01).
            language = str(d.get("language") or "").strip("<|>")
            for listener in self._text_listeners:
                listener(time.monotonic(), d["text"].strip(), language)

    def tts(self, text: str, speaker_id: int) -> int:
        """Start TtsMaker; returns its code. Our own call: the SDK's never counts its message index up."""
        self._tts_index += 1
        request = json.dumps({"index": self._tts_index, "text": text, "speaker_id": speaker_id})
        code, _ = self.client._Call(self._tts_api, request)
        return code

    def wait_spoken(self, text: str, cancelled: threading.Event) -> None:
        """Block until the speaker stops (play_state), an estimate runs out, or `cancelled` is set."""
        estimate = 1.0 + len(text.split()) / 2.5  # ~150 words a minute
        if not self._wait_for(self.speaking.is_set, SPEECH_START_S, cancelled):
            cancelled.wait(estimate)  # no play_state came; guess
            self.stopped_at = time.monotonic()
            return
        self._wait_for(lambda: not self.speaking.is_set(), estimate + 10, cancelled)

    def is_own_voice(self, heard_at: float, guard_s: float) -> bool:
        """Speech recognised while, or just after, the robot talks is probably the robot itself."""
        return self.speaking.is_set() or self.streaming.is_set() or heard_at - self.stopped_at < guard_s

    def play(self, stream_id: str, pcm: bytes) -> int:
        """Queue PCM (16 kHz, mono, 16-bit); the same stream_id continues the sound."""
        code, _ = self.client.PlayStream(APP_NAME, stream_id, pcm)
        return code

    def cut_off(self, method: str) -> bool:
        """Stop the speech that was just started; True once the speaker reports it's quiet."""
        never = threading.Event()
        # A stop sent before the sound starts could miss it.
        self._wait_for(self.speaking.is_set, SPEECH_START_S, never)
        code = CUT_OFFS[method](self)
        if code != 0:
            print(f"  (cut-off {method}: error {code})")
        return self._wait_for(lambda: not self.speaking.is_set(), GOES_QUIET_S, never)

    def stop_playing(self) -> int:
        # Our own call: the SDK's PlayStop drops the answer's code.
        code, _ = self.client._Call(self._stop_play_api, json.dumps({"app_name": APP_NAME}))
        return code

    def _play_silence(self) -> int:
        """A new PlayStream interrupts the one playing (docs/voice.md); unknown if it interrupts TtsMaker."""
        return self.play(f"silence_{time.monotonic_ns()}", SILENCE)

    @staticmethod
    def _wait_for(condition: Callable[[], bool], timeout_s: float, cancelled: threading.Event) -> bool:
        deadline = time.monotonic() + timeout_s
        while not condition():
            if cancelled.is_set() or time.monotonic() >= deadline:
                return False
            time.sleep(0.05)
        return True

    def led(self, rgb: tuple[int, int, int]) -> None:
        self.client.LedControl(*rgb)


CUT_OFFS = {"play_stop": H2Audio.stop_playing, "silence": H2Audio._play_silence}
