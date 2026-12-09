"""Make the H2 speak through Unitree's voice service (vui_service on PC1).

    uv run python features/voice/say.py eth10                              # volume check + "Hello, I am H2"
    uv run python features/voice/say.py eth10 --text "Good morning"        # your own sentence (English voice)
    uv run python features/voice/say.py eth10 --wav hello.wav              # play a WAV file instead
    uv run python features/voice/say.py eth10 --volume 60 --led 0,0,255    # also set volume / light strip

WHAT IT DOES: asks the volume (GetVolume, read-only), then plays sound on the
robot's speaker (TtsMaker or PlayStream). Only with --volume / --led does it change
a setting. It never moves the robot. Test script, not part of h2_bridge.

API: the G1 AudioClient, which Unitree documents as the H2's (needs vui_service
>= 2.3.0.1). speaker_id 1 = English voice, 0 = Chinese; one sentence can't mix them.
WAV files must be 16 kHz, mono, 16-bit. Convert with:
    ffmpeg -i in.mp3 -ar 16000 -ac 1 -sample_fmt s16 out.wav
"""

import argparse
import sys
import time
import wave

SAMPLE_RATE = 16000  # what PlayStream expects (Unitree's docs)
CHUNK_BYTES = SAMPLE_RATE * 2  # 1 s of 16-bit mono per PlayStream call
APP_NAME = "h2_doctor_say"
ENGLISH, CHINESE = 1, 0

# The SDK's RPC error codes (unitree_sdk2py/rpc/internal.py), to make failures readable.
RPC_ERRORS = {
    3001: "unknown error",
    3102: "client could not send",
    3103: "API not registered in the client",
    3104: "timeout: no answer from the voice service (wrong interface? vui_service not running?)",
    3105: "API version mismatch",
    3106: "bad answer data",
    3201: "server could not send",
    3202: "server internal error",
    3203: "server doesn't implement this API (vui_service too old?)",
    3204: "server rejected the parameters",
}


def explain(code):
    return "ok" if code == 0 else f"error {code}: {RPC_ERRORS.get(code, 'see the SDK/vui docs')}"


def read_pcm(path):
    """Raw PCM bytes of a 16 kHz mono 16-bit WAV (header stripped). Exits on a wrong format."""
    with wave.open(path, "rb") as w:
        rate, channels, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        if (rate, channels, width) != (SAMPLE_RATE, 1, 2):
            sys.exit(f"{path}: {rate} Hz, {channels} channel(s), {8 * width}-bit; "
                     f"needs 16000 Hz, 1 channel, 16-bit. Convert with ffmpeg (see --help).")
        return w.readframes(w.getnframes())


def parse_rgb(text):
    try:
        r, g, b = (int(v) for v in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("use R,G,B, e.g. 0,0,255")
    if not all(0 <= v <= 255 for v in (r, g, b)):
        raise argparse.ArgumentTypeError("each value must be 0..255")
    return r, g, b


def parse_volume(text):
    v = int(text)
    if not 0 <= v <= 100:
        raise argparse.ArgumentTypeError("volume must be 0..100")
    return v


def play_wav(client, pcm):
    """Send the PCM in 1 s chunks under one stream id (same id = one continuous stream), then wait for it."""
    stream_id = str(int(time.time() * 1000))
    duration = len(pcm) / (SAMPLE_RATE * 2)
    print(f"playing {duration:.1f} s of audio ...")
    start = time.monotonic()
    try:
        for i in range(0, len(pcm), CHUNK_BYTES):
            result = client.PlayStream(APP_NAME, stream_id, pcm[i:i + CHUNK_BYTES])
            code = result[0] if isinstance(result, tuple) else result
            if code != 0:
                print(f"PlayStream: {explain(code)}")
                return
        time.sleep(max(0.0, duration - (time.monotonic() - start)) + 0.3)
    except KeyboardInterrupt:
        print("stopped")
    finally:
        client.PlayStop(APP_NAME)  # the SDK always returns 0 here, so there's nothing to check


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("interface", help="network interface to the robot, e.g. eth10")
    what = parser.add_mutually_exclusive_group()
    what.add_argument("--text", default="Hello, I am Perceus.", help="sentence to speak (default: %(default)s)")
    what.add_argument("--wav", help="play this WAV file instead (16 kHz, mono, 16-bit)")
    parser.add_argument("--chinese", action="store_true", help="use the Chinese voice (speaker_id 0)")
    parser.add_argument("--speaker", type=int, metavar="ID",
                        help="any speaker_id (documented: 0 Chinese, 1 English; others untested)")
    parser.add_argument("--volume", type=parse_volume, metavar="0-100", help="set the volume first (default: leave it)")
    parser.add_argument("--led", type=parse_rgb, metavar="R,G,B", help="set the light strip, e.g. 0,0,255")
    parser.add_argument("--timeout", type=float, default=10.0, help="seconds to wait for each answer (default: %(default)s)")
    args = parser.parse_args()

    pcm = read_pcm(args.wav) if args.wav else None  # check the file before touching the robot

    from unitree_sdk2py.core.channel import ChannelFactoryInitialize
    from unitree_sdk2py.g1.audio.g1_audio_client import AudioClient

    ChannelFactoryInitialize(0, args.interface)
    client = AudioClient()
    client.SetTimeout(args.timeout)
    client.Init()

    code, data = client.GetVolume()
    print(f"GetVolume: {explain(code)}  {data if data is not None else ''}")
    if code != 0:
        sys.exit("The voice service didn't answer; stopping here.")

    if args.volume is not None:
        print(f"SetVolume({args.volume}): {explain(client.SetVolume(args.volume))}")

    if args.led:
        print(f"LedControl{args.led}: {explain(client.LedControl(*args.led))}")

    if pcm is not None:
        play_wav(client, pcm)
    else:
        speaker = args.speaker if args.speaker is not None else (CHINESE if args.chinese else ENGLISH)
        print(f"TtsMaker({args.text!r}, {speaker}): {explain(client.TtsMaker(args.text, speaker))}")
        # TtsMaker returns once the request is accepted; the speech plays on its own afterwards.


if __name__ == "__main__":
    main()
