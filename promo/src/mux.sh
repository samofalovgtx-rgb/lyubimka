#!/bin/bash
# bash mux.sh <uk|en> <вихідний.mp4> [папка кадрів]  — склеює кадри з папки (типово <uk|en>) і music_<мова>.wav
set -e
ffmpeg -y -hide_banner -loglevel error -framerate 60 -i "${3:-$1}/%04d.jpg" -i "music_$1.wav" \
  -vf "scale=in_range=full:out_range=tv:out_color_matrix=bt709:flags=accurate_rnd,format=yuv420p" \
  -c:v libx264 -preset medium -crf 18 -maxrate 14M -bufsize 28M -profile:v high -level 4.2 -g 120 -bf 2 \
  -color_primaries bt709 -color_trc bt709 -colorspace bt709 -color_range tv \
  -c:a aac -b:a 256k -ar 48000 -t 32 -movflags +faststart "$2"
