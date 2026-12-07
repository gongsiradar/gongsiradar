#!/usr/bin/env bash
# 다음 갱신 시각까지 기다려요 (20분 간격, 최대 21분)
python3 - <<'P'
import time
t = time.time()
step = 20 * 60
wait = step - (t % step) + 90  # 20분 칸이 끝나고 1분 30초 뒤 (체결 기록이 쌓이게)
time.sleep(min(wait, 21 * 60))
P
