#!/bin/sh
# Downloads socialize mode's models (~375 MB) into features/socialize/models/ (gitignored):
# Kokoro (the voice) and YOLOX-tiny (the person detector). Files already there are kept.
set -e
cd "$(dirname "$0")"
mkdir -p models

get() {
    file="models/${1##*/}"
    [ -f "$file" ] && return
    curl -fL -o "$file.part" "$1"
    mv "$file.part" "$file"
}

get https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
get https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
get https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx
