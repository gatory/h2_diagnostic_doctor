"""Which call makes the robot stop talking? Starts a long sentence, cuts it off after 3 s, once per method.

    uv run python features/socialize/cut_off_test.py eth10

Listen as well: play_state is the robot's own report. Only speaks, never moves the robot.
Put the method that works in config.toml: [voice.tts_maker] cut_off.
"""

import sys
import time

from robot import CUT_OFFS, H2Audio

SENTENCE = ("I am going to keep talking for quite a long time, so that you can hear whether I stop in the middle. "
            "One, two, three, four, five, six, seven, eight, nine, ten, eleven, twelve, thirteen, fourteen, fifteen.")
SPEAKER_ID = 6
TALK_S = 3.0
SENTENCE_END_S = 30.0


def wait_until(condition, timeout_s: float) -> bool:
    deadline = time.monotonic() + timeout_s
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.05)
    return condition()


def try_method(audio: H2Audio, method: str) -> None:
    print(f"\n{method}: talking...")
    code = audio.tts(SENTENCE, SPEAKER_ID)
    if code != 0 or not wait_until(audio.speaking.is_set, 5.0):
        print(f"{method}: no result, the robot didn't start talking (TtsMaker code {code})")
        return
    time.sleep(TALK_S)
    if not audio.speaking.is_set():
        print(f"{method}: no result, the robot stopped by itself before the cut-off")
        return
    started = time.monotonic()
    quiet = audio.cut_off(method)
    print(f"{method}: {'QUIET' if quiet else 'STILL TALKING'} after {time.monotonic() - started:.2f} s")
    if not wait_until(lambda: not audio.speaking.is_set(), SENTENCE_END_S):
        print("  (play_state never went back to 0)")
    time.sleep(1.0)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    audio = H2Audio(sys.argv[1])
    for method in CUT_OFFS:
        try_method(audio, method)


if __name__ == "__main__":
    main()
