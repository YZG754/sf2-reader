"""最小 MIDI 文件（SMF）解析：给钢琴卷帘导入试听用，无第三方依赖。
外接 MIDI 键盘输入走可选的 mido/rtmidi（见 gui）。"""
from __future__ import annotations

from .i18n import tr
import struct


def _read_vlq(data: bytes, pos: int):
    value = 0
    while pos < len(data):
        b = data[pos]
        pos += 1
        value = (value << 7) | (b & 0x7F)
        if not (b & 0x80):
            break
    return value, pos


def parse_midi_file(path: str) -> dict:
    """返回 {"notes": [(start_sec, key, vel, dur_sec)], "bpm": float}。
    只取音符事件，合并所有轨道/通道，处理 tempo 变化。"""
    with open(path, "rb") as fh:
        data = fh.read()
    if len(data) < 14 or data[0:4] != b"MThd":
        raise ValueError(tr("midi_not_standard"))
    header_len = struct.unpack_from(">I", data, 4)[0]
    _fmt, n_tracks, division = struct.unpack_from(">HHH", data, 8)
    if division & 0x8000:
        raise ValueError(tr("midi_smpte"))
    ticks_per_beat = division or 480
    pos = 8 + header_len

    raw_notes = []   # (start_tick, key, vel, dur_tick)
    tempo_events = [(0, 500000)]  # (tick, 微秒/拍)
    for _ in range(n_tracks):
        if pos + 8 > len(data) or data[pos:pos + 4] != b"MTrk":
            break
        track_len = struct.unpack_from(">I", data, pos + 4)[0]
        track = data[pos + 8: pos + 8 + track_len]
        pos += 8 + track_len
        tick = 0
        i = 0
        running_status = None
        active = {}  # (channel, key) -> (start_tick, vel)
        while i < len(track):
            delta, i = _read_vlq(track, i)
            tick += delta
            if i >= len(track):
                break
            status = track[i]
            if status & 0x80:
                i += 1
                if status < 0xF0:
                    running_status = status
            else:
                status = running_status
                if status is None:
                    break
            if status == 0xFF:  # 元事件
                if i >= len(track):
                    break
                meta_type = track[i]
                i += 1
                length, i = _read_vlq(track, i)
                payload = track[i:i + length]
                i += length
                if meta_type == 0x51 and length == 3:
                    tempo_events.append((tick, int.from_bytes(payload, "big")))
                continue
            if status in (0xF0, 0xF7):  # SysEx
                length, i = _read_vlq(track, i)
                i += length
                continue
            kind = status & 0xF0
            channel = status & 0x0F
            n_data = 1 if kind in (0xC0, 0xD0) else 2
            if i + n_data > len(track):
                break
            d1 = track[i]
            d2 = track[i + 1] if n_data == 2 else 0
            i += n_data
            if kind == 0x90 and d2 > 0:
                active[(channel, d1)] = (tick, d2)
            elif kind == 0x80 or (kind == 0x90 and d2 == 0):
                started = active.pop((channel, d1), None)
                if started is not None:
                    raw_notes.append((started[0], d1, started[1],
                                      max(1, tick - started[0])))
        for (channel, key), (start_tick, vel) in active.items():
            raw_notes.append((start_tick, key, vel, ticks_per_beat))

    tempo_events.sort()
    def tick_to_sec(tick: int) -> float:
        sec = 0.0
        prev_tick, prev_tempo = tempo_events[0]
        for t, tempo in tempo_events[1:]:
            if tick <= t:
                break
            sec += (t - prev_tick) * prev_tempo / 1e6 / ticks_per_beat
            prev_tick, prev_tempo = t, tempo
        sec += (tick - prev_tick) * prev_tempo / 1e6 / ticks_per_beat
        return sec

    notes = []
    for start_tick, key, vel, dur_tick in raw_notes:
        start = tick_to_sec(start_tick)
        dur = max(0.05, tick_to_sec(start_tick + dur_tick) - start)
        notes.append((start, key, vel, dur))
    notes.sort()
    bpm = 60e6 / tempo_events[-1][1] if tempo_events else 120.0
    return {"notes": notes, "bpm": bpm}
