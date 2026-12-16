"""Listen to the H2: print what Unitree's speech recognition hears, and optionally record the microphone.

    uv run python features/voice/listen.py eth10                 # print rt/audio_msg (recognised text, play state)
    uv run python features/voice/listen.py eth10 --mic           # also show the microphone level once a second
    uv run python features/voice/listen.py eth10 --record 5      # also save 5 s of microphone audio to a WAV

READ-ONLY: subscribes to rt/audio_msg and joins the microphone multicast group.
Sends nothing to the robot. Test script, not part of h2_bridge.

Both only work while the microphone is ON (wake-up mode, set in the Unitree app or
with the remote). Microphone audio: UDP multicast 239.168.123.161:5555, 16 kHz,
mono, 16-bit, already noise-reduced (Unitree's H2 VuiClient docs).
Recordings contain people's voices: don't commit them.
"""

import argparse
import array
import json
import math
import sys
import threading
import time
import wave

from h2_bridge.robot.sensors import MIC_GROUP, MIC_PORT, MIC_SAMPLE_RATE
from h2_bridge.utils.multicast import interface_ip, join_multicast, receive


def on_audio_msg(msg):
    """rt/audio_msg carries JSON: speech results ({"text": ...}) or play state ({"play_state": 0|1})."""
    stamp = time.strftime("%H:%M:%S")
    try:
        d = json.loads(msg.data)
    except (ValueError, TypeError):
        print(f"{stamp}  raw: {msg.data!r}", flush=True)
        return
    if "play_state" in d:
        print(f"{stamp}  [speaker {'STARTED' if d['play_state'] == 1 else 'stopped'}]", flush=True)
    elif "text" in d:
        final = "final" if d.get("is_final", True) else "partial"
        print(f"{stamp}  heard: {d['text']!r}  conf={d.get('confidence')}  lang={d.get('language')}  "
              f"angle={d.get('angle')}  speaker={d.get('speaker_id')}  sense={d.get('sense')}  ({final})",
              flush=True)
    else:
        print(f"{stamp}  other: {d}", flush=True)


def mic_thread(local_ip, record_s, wav_path, show_level, done):
    """Join the microphone multicast group; print the level and/or save `record_s` seconds to `wav_path`."""
    sock = join_multicast(MIC_GROUP, MIC_PORT, local_ip)

    want = int(record_s * MIC_SAMPLE_RATE * 2) if record_s else 0
    recorded = bytearray()
    window = array.array("h")
    window_start = time.monotonic()
    print(f"microphone: joined {MIC_GROUP}:{MIC_PORT} on {local_ip}", flush=True)
    while not done.is_set():
        packet = receive(sock, timeout=2.0)
        if packet is None:
            print("microphone: nothing for 2 s (mic off (L1+L2), or not in a listening window)", flush=True)
            continue
        if want and len(recorded) < want:
            recorded += packet
            if len(recorded) >= want:
                save_wav(wav_path, bytes(recorded[:want]))
                if not show_level:
                    break
        if show_level:
            window.frombytes(packet[: len(packet) // 2 * 2])
            if time.monotonic() - window_start >= 1.0:
                rms = math.sqrt(sum(v * v for v in window) / len(window)) if window else 0.0
                dbfs = 20 * math.log10(rms / 32768) if rms > 0 else -120.0
                bar = "#" * max(0, int((dbfs + 70) / 2))
                print(f"microphone: {dbfs:6.1f} dBFS {bar}", flush=True)
                window = array.array("h")
                window_start = time.monotonic()
    sock.close()


def save_wav(path, pcm):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(MIC_SAMPLE_RATE)
        w.writeframes(pcm)
    print(f"microphone: saved {len(pcm) / (MIC_SAMPLE_RATE * 2):.1f} s to {path}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("interface", help="network interface to the robot, e.g. eth10")
    parser.add_argument("--mic", action="store_true", help="show the microphone level once a second")
    parser.add_argument("--record", type=float, metavar="SECONDS", help="save this many seconds of microphone audio")
    parser.add_argument("--wav", default=None, help="file for --record (default: mic_<time>.wav here)")
    args = parser.parse_args()

    from unitree_sdk2py.core.channel import ChannelFactoryInitialize, ChannelSubscriber
    from unitree_sdk2py.idl.std_msgs.msg.dds_ import String_

    ChannelFactoryInitialize(0, args.interface)
    sub = ChannelSubscriber("rt/audio_msg", String_)
    sub.Init(on_audio_msg, 10)
    print("listening on rt/audio_msg (say something; Ctrl-C to quit)", flush=True)

    done = threading.Event()
    if args.mic or args.record:
        try:
            local_ip = interface_ip(args.interface)
        except OSError as e:
            sys.exit(f"{e}. Check `ip -br addr`.")
        wav_path = args.wav or time.strftime("mic_%H%M%S.wav")
        threading.Thread(target=mic_thread, daemon=True,
                         args=(local_ip, args.record, wav_path, args.mic, done)).start()
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        done.set()
        print()


if __name__ == "__main__":
    main()
