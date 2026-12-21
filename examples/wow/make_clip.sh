#!/bin/sh
set -e
cd "$(dirname "$0")"
SRC=${1:?usage: make_clip.sh bigbuckbunny.mp4}
ffmpeg -loglevel error -y -i "$SRC" -vf "scale=128:72:flags=lanczos" -an -c:v mpeg1video -bf 0 -g 132 -q:v 4 -f mpeg1video clip.m1v
ffmpeg -loglevel error -y -i "$SRC" -frames:v 3 -vf "scale=128:72:flags=lanczos" -an -c:v mpeg1video -bf 0 -g 132 -q:v 4 -f mpeg1video clip3.m1v
