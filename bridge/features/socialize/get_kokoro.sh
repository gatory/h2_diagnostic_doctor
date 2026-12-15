#!/bin/sh
# Downloads the Kokoro voice model (~350 MB) into features/socialize/models/ (gitignored).
set -e
cd "$(dirname "$0")"
mkdir -p models
for file in kokoro-v1.0.onnx voices-v1.0.bin; do
    [ -f "models/$file" ] && continue
    curl -fL -o "models/$file.part" "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/$file"
    mv "models/$file.part" "models/$file"
done
