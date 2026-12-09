# features/vision

Standalone experiments with a local vision model (VLM) and the H2's head camera. Read-only: they read the camera and ask Ollama, and never command the robot. Not part of `h2_bridge` and never imported by it.

## look_chat.py

A typed chat about what the head camera sees. Each question goes to Ollama with the newest frame, and the answer streams in word by word. Run it on the Thor.

```
# once: camera setup from docs/cameras.md (modules + nvargus-daemon), and a model
ollama pull qwen2.5vl:7b

python3 look_chat.py                      # head camera sensor 0
python3 look_chat.py --model gemma3:12b   # another model
python3 look_chat.py --width 896          # smaller frames = faster answers
python3 look_chat.py --image cam0.jpg     # a fixed picture, no camera
```

Commands in the chat: `/clear` forgets the conversation, `/save` keeps the last frame sent (as `look_<time>.jpg`), `/quit` exits.

How it works: GStreamer runs in the background and saves 2 small JPEGs a second to a temp folder. On each question the script takes the newest complete one. Only the newest question carries a picture, while earlier turns are sent as text only, so the model remembers the talk but not the old images. After every answer it prints the frame's age and size, plus the time to the first word and the total time.

Only one program can open a camera sensor at a time, so stop any other head-camera stream first.

## look_talk.py

The same idea, by voice: you speak, the robot looks through its head camera and answers out loud. It uses Unitree's speech recognition on `rt/audio_msg` and the robot's speaker via TtsMaker, English or Chinese. The voice part is copied from `features/voice/chat.py` (branch `test/convo_speech`), so this folder runs on its own. Camera and Ollama come from `look_chat.py`.

```
# voice assistant in wake-up mode first (remote L1 + L2), see docs/voice.md
uv run python look_talk.py eth10                         # speak
uv run python look_talk.py eth10 --type                  # type, it still answers aloud
uv run python look_talk.py eth10 --led --width 896       # light strip; smaller frames = faster
uv run python look_talk.py --no-robot --image cam0.jpg   # no robot, typed, printed only
```

Every question carries the newest frame. The model is told to describe it only when asked about what it sees.
