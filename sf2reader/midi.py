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


def _write_vlq(value: int) -> bytes:
    value = max(0, int(value))
    chunks = [value & 0x7F]
    value >>= 7
    while value:
        chunks.append((value & 0x7F) | 0x80)
        value >>= 7
    return bytes(reversed(chunks))


def write_midi_file(path: str, notes, bpm: float = 120.0,
                    ticks_per_beat: int = 480) -> int:
    """把音符写成标准 MIDI 文件（format 0，单轨）。
    notes: [(start_sec, key, vel, dur_sec)]，与 parse_midi_file 返回格式一致，
    导出后再导入可往返。返回写入的音符数。"""
    bpm = bpm if bpm and bpm > 0 else 120.0
    sec_per_beat = 60.0 / bpm
    tempo_us = int(round(60e6 / bpm))
    events = []  # (tick, order, bytes)  order: note-off 先于同 tick 的 note-on
    count = 0
    for start, key, vel, dur in notes:
        key = max(0, min(127, int(key)))
        vel = max(1, min(127, int(vel)))
        start_tick = int(round(max(0.0, start) / sec_per_beat * ticks_per_beat))
        dur_tick = max(1, int(round(max(0.01, dur) / sec_per_beat
                                    * ticks_per_beat)))
        events.append((start_tick, 1, bytes([0x90, key, vel])))
        events.append((start_tick + dur_tick, 0, bytes([0x80, key, 0x40])))
        count += 1
    events.sort(key=lambda e: (e[0], e[1]))
    track = bytearray()
    track += _write_vlq(0) + b"\xff\x51\x03" + tempo_us.to_bytes(3, "big")
    track += _write_vlq(0) + b"\xff\x58\x04\x04\x02\x18\x08"  # 4/4
    last_tick = 0
    for tick, _order, payload in events:
        track += _write_vlq(tick - last_tick) + payload
        last_tick = tick
    track += _write_vlq(0) + b"\xff\x2f\x00"
    header = b"MThd" + struct.pack(">IHHH", 6, 0, 1, ticks_per_beat)
    with open(path, "wb") as fh:
        fh.write(header)
        fh.write(b"MTrk" + struct.pack(">I", len(track)) + bytes(track))
    return count
