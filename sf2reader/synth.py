"""试音合成：优先 FluidSynth（ctypes，若系统装了），否则纯 Python 回退合成。
回退合成：按预设→乐器区域匹配键位/力度，采样变调重采样（线性插值），
音量包络 ADSR（timecents）、衰减、声像、循环、低通滤波
（initialFilterFc/Q 的 RBJ 双二阶）、颤音/调制 LFO→音高。
输出 16 位立体声 WAV 字节。"""
from __future__ import annotations

import ctypes
import io
import math
import os
import sys
import threading
import wave
from array import array
from collections import OrderedDict

from .model import (
    GEN_ATTACK_VOL_ENV, GEN_COARSE_TUNE, GEN_DECAY_VOL_ENV, GEN_DELAY_MOD_LFO,
    GEN_DELAY_VIB_LFO, GEN_DELAY_VOL_ENV,
    GEN_END_ADDRS_COARSE, GEN_END_ADDRS_OFFSET, GEN_ENDLOOP_ADDRS_OFFSET,
    GEN_ENDLOOP_COARSE, GEN_FINE_TUNE, GEN_FREQ_MOD_LFO, GEN_FREQ_VIB_LFO,
    GEN_HOLD_VOL_ENV, GEN_INITIAL_ATTENUATION, GEN_INITIAL_FILTER_FC,
    GEN_INITIAL_FILTER_Q,
    GEN_INSTRUMENT, GEN_KEYNUM, GEN_MOD_LFO_TO_PITCH,
    GEN_OVERRIDING_ROOT_KEY, GEN_PAN,
    GEN_RELEASE_VOL_ENV, GEN_SAMPLE_ID, GEN_SAMPLE_MODES, GEN_SCALE_TUNING,
    GEN_START_ADDRS_COARSE, GEN_START_ADDRS_OFFSET, GEN_STARTLOOP_ADDRS_OFFSET,
    GEN_STARTLOOP_COARSE, GEN_SUSTAIN_VOL_ENV, GEN_VELOCITY,
    GEN_VIB_LFO_TO_PITCH, Preset,
)
from .units import absolute_cents_to_hz
from .parser import SoundFont

OUT_RATE = 44100


def _timecents_to_sec(tc: int) -> float:
    if tc <= -12000:
        return 0.0
    return 2.0 ** (tc / 1200.0)


def _merged_gens(global_zone, zone) -> dict:
    gens = {}
    if global_zone is not None:
        for g in global_zone.generators:
            gens[g.oper] = g.amount
    for g in zone.generators:
        gens[g.oper] = g.amount
    return gens


def _range_of(gens: dict, oper: int) -> tuple:
    v = gens.get(oper)
    if v is None:
        return (0, 127)
    return (v & 0xFF, (v >> 8) & 0xFF)


def find_voices(sf: SoundFont, preset: Preset, key: int, vel: int) -> list:
    """返回 [(sample_index, gens_dict)]，已按预设/乐器两层区域过滤。"""
    voices = []
    p_global = None
    for z in preset.zones:
        if z.gen(GEN_INSTRUMENT) is None:
            p_global = z
    for pz in preset.zones:
        ig = pz.gen(GEN_INSTRUMENT)
        if ig is None or not (0 <= ig.amount < len(sf.instruments)):
            continue
        p_gens = _merged_gens(p_global, pz)
        lo, hi = _range_of(p_gens, 43)
        if not (lo <= key <= hi):
            continue
        vlo, vhi = _range_of(p_gens, 44)
        if not (vlo <= vel <= vhi):
            continue
        instrument = sf.instruments[ig.amount]
        i_global = None
        for z in instrument.zones:
            if z.gen(GEN_SAMPLE_ID) is None:
                i_global = z
        for iz in instrument.zones:
            sg = iz.gen(GEN_SAMPLE_ID)
            if sg is None or not (0 <= sg.amount < len(sf.samples)):
                continue
            i_gens = _merged_gens(i_global, iz)
            lo, hi = _range_of(i_gens, 43)
            if not (lo <= key <= hi):
                continue
            vlo, vhi = _range_of(i_gens, 44)
            if not (vlo <= vel <= vhi):
                continue
            # 预设层生成器叠加（相对值简化为直接覆盖衰减/声像等）
            merged = dict(i_gens)
            for oper in (GEN_INITIAL_ATTENUATION, GEN_PAN, GEN_FINE_TUNE,
                         GEN_COARSE_TUNE, GEN_INITIAL_FILTER_FC,
                         GEN_INITIAL_FILTER_Q, GEN_VIB_LFO_TO_PITCH,
                         GEN_MOD_LFO_TO_PITCH):
                if oper in p_gens and oper in merged:
                    merged[oper] = merged[oper] + p_gens[oper]
                elif oper in p_gens:
                    merged[oper] = p_gens[oper]
            voices.append((sg.amount, merged))
    return voices


def _render_voice(sf, sample_index, gens, key, vel, duration, release_at,
                  bend_semitones: float = 0.0, cancel=None):
    sh = sf.samples[sample_index]
    data = sf.read_sample(sample_index)
    if not data or sh.sample_rate <= 0:
        return None
    start_off = gens.get(GEN_START_ADDRS_OFFSET, 0) + 32768 * gens.get(GEN_START_ADDRS_COARSE, 0)
    end_off = gens.get(GEN_END_ADDRS_OFFSET, 0) + 32768 * gens.get(GEN_END_ADDRS_COARSE, 0)
    loop_start = (sh.start_loop - sh.start
                  + gens.get(GEN_STARTLOOP_ADDRS_OFFSET, 0)
                  + 32768 * gens.get(GEN_STARTLOOP_COARSE, 0))
    loop_end = (sh.end_loop - sh.start
                + gens.get(GEN_ENDLOOP_ADDRS_OFFSET, 0)
                + 32768 * gens.get(GEN_ENDLOOP_COARSE, 0))
    src_start = max(0, start_off)
    src_end = min(len(data), len(data) + end_off) if end_off else len(data)
    if src_end <= src_start:
        return None
    loop_mode = gens.get(GEN_SAMPLE_MODES, 0) & 3
    has_loop = loop_mode in (1, 3) and 0 <= loop_start < loop_end <= len(data)

    root = gens.get(GEN_OVERRIDING_ROOT_KEY, sh.original_pitch)
    if not 0 <= root < 128:
        root = sh.original_pitch if 0 <= sh.original_pitch < 128 else 60
    fixed_key = gens.get(GEN_KEYNUM, -1)
    play_key = fixed_key if 0 <= fixed_key <= 127 else key
    scale = gens.get(GEN_SCALE_TUNING, 100) / 100.0
    semis = ((play_key - root) * scale + bend_semitones
             + gens.get(GEN_COARSE_TUNE, 0)
             + (gens.get(GEN_FINE_TUNE, 0) + sh.pitch_correction) / 100.0)
    rate = sh.sample_rate * (2.0 ** (semis / 12.0))
    step = rate / OUT_RATE

    fixed_vel = gens.get(GEN_VELOCITY, -1)
    use_vel = fixed_vel if 0 <= fixed_vel <= 127 else vel
    atten_db = gens.get(GEN_INITIAL_ATTENUATION, 0) / 10.0
    gain = (use_vel / 127.0) ** 1.5 * (10.0 ** (-atten_db / 20.0))
    pan = max(-500, min(500, gens.get(GEN_PAN, 0))) / 500.0
    gain_l = gain * math.cos((pan + 1) * math.pi / 4)
    gain_r = gain * math.sin((pan + 1) * math.pi / 4)

    delay = _timecents_to_sec(gens.get(GEN_DELAY_VOL_ENV, -12000))
    attack = max(0.001, _timecents_to_sec(gens.get(GEN_ATTACK_VOL_ENV, -12000)))
    hold = _timecents_to_sec(gens.get(GEN_HOLD_VOL_ENV, -12000))
    decay = _timecents_to_sec(gens.get(GEN_DECAY_VOL_ENV, -12000))
    sustain_db = gens.get(GEN_SUSTAIN_VOL_ENV, 0) / 10.0
    sustain = 10.0 ** (-sustain_db / 20.0)
    release = max(0.01, _timecents_to_sec(gens.get(GEN_RELEASE_VOL_ENV, -12000)))

    total = int(duration * OUT_RATE)
    # 包络分段预计算（列表推导比逐采样分支快得多）
    env = _envelope(total, delay, attack, hold, decay, sustain,
                    release_at, release)
    audible = len(env)
    if not has_loop and step > 0:
        # 无循环采样播完即静音：12 秒延音上限不为短采样空转
        audible = min(audible, int((src_end - src_start) / step) + 2)
        env = env[:audible]
    if audible == 0:
        return array("f"), array("f")
    # 颤音/调制 LFO→音高（深度单位音分，频率绝对音分，延迟 timecents）
    vib_depth = gens.get(GEN_VIB_LFO_TO_PITCH, 0)
    mod_depth = gens.get(GEN_MOD_LFO_TO_PITCH, 0)
    pitch_mod = bool(vib_depth or mod_depth)
    raw = [0.0] * audible
    pos = float(src_start)
    n = 0
    inv = 1.0 / 32768.0
    data_len = len(data)
    if pitch_mod:
        n = _render_pitch_mod(
            raw, data, src_start, src_end, loop_start, loop_end,
            has_loop, loop_mode, release_at, step,
            vib_depth, _timecents_to_sec(gens.get(GEN_DELAY_VIB_LFO, -12000)),
            absolute_cents_to_hz(gens.get(GEN_FREQ_VIB_LFO, 0)),
            mod_depth, _timecents_to_sec(gens.get(GEN_DELAY_MOD_LFO, -12000)),
            absolute_cents_to_hz(gens.get(GEN_FREQ_MOD_LFO, 0)),
            cancel=cancel)
    # 采样分段重采样：每段内位置单调，段界处理循环回绕
    while not pitch_mod and n < audible:
        if cancel is not None and cancel():
            raise InterruptedError("cancelled")
        # 模式 3：松键后离开循环，继续播完尾段
        if (has_loop and loop_mode == 3 and release_at is not None
                and n / OUT_RATE >= release_at):
            has_loop = False
        limit = loop_end if has_loop else src_end
        if pos >= limit or pos >= src_end:
            looping = has_loop and (loop_mode == 1 or release_at is None
                                    or n / OUT_RATE < release_at)
            if looping and pos >= loop_end:
                pos = loop_start + (pos - loop_end) % max(1, loop_end - loop_start)
            elif looping and pos >= src_end and src_end >= loop_end:
                pos = loop_start + (pos - loop_end) % max(1, loop_end - loop_start)
            else:
                break
            limit = loop_end
        span_end = min(limit, src_end) if has_loop else src_end
        if span_end <= pos:
            break
        count = int((span_end - pos) / step) + 1
        count = min(count, audible - n)
        if has_loop and loop_mode == 3 and release_at is not None:
            left = int(release_at * OUT_RATE) - n
            if left > 0:
                count = min(count, left)
        if count <= 0:
            break
        base = pos
        # 线性插值重采样（局部变量绑定，推导式内联）
        seg = []
        append = seg.append
        d = data
        dl = data_len
        for i in range(count):
            p = base + i * step
            idx = int(p)
            if idx >= dl:
                append(0.0)
            else:
                frac = p - idx
                s0 = d[idx]
                s1 = d[idx + 1] if idx + 1 < dl else s0
                append((s0 + (s1 - s0) * frac) * inv)
        raw[n:n + count] = seg
        n += count
        pos = base + count * step
    _apply_lowpass(raw, n, gens, cancel=cancel)
    out_l = array("f", [s * e * gain_l for s, e in zip(raw, env)])
    out_r = array("f", [s * e * gain_r for s, e in zip(raw, env)])
    return out_l, out_r


def _render_pitch_mod(raw, data, src_start, src_end, loop_start, loop_end,
                      has_loop, loop_mode, release_at, step,
                      vib_depth, vib_delay, vib_freq,
                      mod_depth, mod_delay, mod_freq, cancel=None):
    """带 LFO 音高调制的逐采样重采样。返回实际渲染的采样点数。"""
    audible = len(raw)
    pos = float(src_start)
    inv = 1.0 / 32768.0
    data_len = len(data)
    two_pi = 2.0 * math.pi
    loop_len = max(1, loop_end - loop_start)
    for i in range(audible):
        if cancel is not None and i % 8192 == 0 and cancel():
            raise InterruptedError("cancelled")
        t = i / OUT_RATE
        looping = has_loop and (loop_mode == 1 or release_at is None
                                or t < release_at)
        if pos >= src_end or (looping and pos >= loop_end):
            if looping:
                pos = loop_start + (pos - loop_end) % loop_len
            else:
                return i
        idx = int(pos)
        if idx >= data_len:
            return i
        frac = pos - idx
        s0 = data[idx]
        s1 = data[idx + 1] if idx + 1 < data_len else s0
        raw[i] = (s0 + (s1 - s0) * frac) * inv
        cents = 0.0
        if vib_depth and t > vib_delay:
            cents += vib_depth * math.sin(
                two_pi * vib_freq * (t - vib_delay))
        if mod_depth and t > mod_delay:
            cents += mod_depth * math.sin(
                two_pi * mod_freq * (t - mod_delay))
        pos += step * (2.0 ** (cents / 1200.0))
    return audible


def _apply_lowpass(raw, count, gens, cancel=None):
    """RBJ 双二阶低通：截止 initialFilterFc（绝对音分→Hz），
    Q 由 initialFilterQ（centibels→dB→线性 Q=10^(dB/20)）。
    截止接近全开且 Q 低时跳过（不改变声音也不花时间）。"""
    fc = absolute_cents_to_hz(gens.get(GEN_INITIAL_FILTER_FC, 13500))
    q_db = gens.get(GEN_INITIAL_FILTER_Q, 0) / 10.0
    if count <= 0 or (fc >= 16000 and q_db <= 0.5):
        return
    fc = max(40.0, min(18000.0, fc))
    q = max(0.5, min(12.0, 10.0 ** (q_db / 20.0)))
    w = 2.0 * math.pi * fc / OUT_RATE
    alpha = math.sin(w) / (2.0 * q)
    cos_w = math.cos(w)
    b0 = (1.0 - cos_w) / 2.0
    b1 = 1.0 - cos_w
    b2 = b0
    a0 = 1.0 + alpha
    a1 = -2.0 * cos_w
    a2 = 1.0 - alpha
    b0, b1, b2, a1, a2 = b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0
    x1 = x2 = y1 = y2 = 0.0
    for i in range(count):
        if cancel is not None and i % 8192 == 0 and cancel():
            raise InterruptedError("cancelled")
        x = raw[i]
        y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        raw[i] = y
        x2, x1 = x1, x
        y2, y1 = y1, y


def _envelope(total, delay, attack, hold, decay, sustain, release_at, release):
    """音量包络数组；释音结束后截断（返回长度 <= total）。"""
    rate = OUT_RATE
    end = total
    if release_at is not None:
        end = min(total, int((release_at + release) * rate) + 1)
    env = [0.0] * end
    d_n = int(delay * rate)
    a_n = max(1, int(attack * rate))
    h_n = int(hold * rate)
    dec_n = int(decay * rate) if decay > 0 else 0
    # 起音
    lo, hi = d_n, min(end, d_n + a_n)
    if hi > lo:
        inv = 1.0 / a_n
        env[lo:hi] = [(i - d_n) * inv for i in range(lo, hi)]
    # 保持
    lo, hi = d_n + a_n, min(end, d_n + a_n + h_n)
    if hi > lo:
        env[lo:hi] = [1.0] * (hi - lo)
    # 衰减到延音（decay 时间是衰减 100 dB 所需时间，逐点乘因子）
    lo = d_n + a_n + h_n
    hi = min(end, lo + dec_n)
    if dec_n and hi > lo:
        factor = 10.0 ** (-100.0 / 20.0 / dec_n)
        level = 1.0
        for i in range(lo, hi):
            level *= factor
            if level <= sustain:
                env[i:hi] = [sustain] * (hi - i)
                break
            env[i] = level
    # 延音
    lo = d_n + a_n + h_n + dec_n
    if end > lo:
        floor = sustain if not dec_n or sustain >= 1e-5 else 0.0
        env[lo:end] = [floor] * (end - lo)
        if floor == 0.0 and release_at is None:
            end = lo            # 衰减到零后不再空转（12 秒上限下尤其重要）
            env = env[:end]
    # 释音：从释音时刻电平线性落到 0
    if release_at is not None:
        r_n = int(release_at * rate)
        if r_n < end:
            level = env[r_n]
            rel_n = max(1, int(release * rate))
            factor = 10.0 ** (-100.0 / 20.0 / rel_n)
            stop = min(end, r_n + rel_n)
            for i in range(r_n, stop):
                env[i] = level
                level *= factor
            if stop < end:
                env[stop:end] = [0.0] * (end - stop)
    return env


MAX_VOICES = 32          # 复音上限，超出抢最旧的声部
_VEL_BUCKET = 8          # 力度分桶宽度（缓存键），听感差异可忽略


def _vel_bucket(vel: int) -> int:
    return min(127, (max(1, vel) // _VEL_BUCKET) * _VEL_BUCKET + _VEL_BUCKET // 2)


class NoteCache:
    """预设+键位+力度桶 -> WAV 字节的 LRU 缓存。重复弹同一音直接命中，
    不再重渲染。编辑/换文件时由调用方 clear()。线程安全。"""

    def __init__(self, max_entries: int = 256, max_bytes: int = 64 * 1024 * 1024):
        self._cache: OrderedDict = OrderedDict()
        self._bytes = 0
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def _key(self, sf, preset, key, vel, duration, release_at, bend=0.0):
        return (sf.path, sf.file_size, id(preset), preset.bank, preset.patch,
                key, _vel_bucket(vel), round(duration, 3),
                None if release_at is None else round(release_at, 3),
                round(float(bend), 2))

    def get(self, sf, preset, key, vel, duration, release_at, bend=0.0):
        k = self._key(sf, preset, key, vel, duration, release_at, bend)
        with self._lock:
            wav = self._cache.get(k)
            if wav is not None:
                self._cache.move_to_end(k)
                self.hits += 1
            else:
                self.misses += 1
            return wav

    def put(self, sf, preset, key, vel, duration, release_at, wav, bend=0.0):
        k = self._key(sf, preset, key, vel, duration, release_at, bend)
        with self._lock:
            old = self._cache.pop(k, None)
            if old is not None:
                self._bytes -= len(old)
            self._cache[k] = wav
            self._bytes += len(wav)
            while (len(self._cache) > self.max_entries
                   or self._bytes > self.max_bytes) and self._cache:
                _k, evicted = self._cache.popitem(last=False)
                self._bytes -= len(evicted)

    def clear(self):
        with self._lock:
            self._cache.clear()
            self._bytes = 0

    def __len__(self):
        with self._lock:
            return len(self._cache)


note_cache = NoteCache()


def _mix_voices(sf, preset, key, vel, duration, release_at, total,
                bend_semitones: float = 0.0, cancel=None):
    voices = find_voices(sf, preset, key, vel)[:MAX_VOICES]
    if len(voices) == 1:
        rendered = _render_voice(sf, voices[0][0], voices[0][1], key, vel,
                                 duration, release_at, bend_semitones,
                                 cancel=cancel)
        if rendered is not None:
            return rendered
    mix_l = [0.0] * total
    mix_r = [0.0] * total
    for sample_index, gens in voices:
        rendered = _render_voice(sf, sample_index, gens, key, vel,
                                 duration, release_at, bend_semitones,
                                 cancel=cancel)
        if rendered is None:
            continue
        vl, vr = rendered
        n = min(total, len(vl))
        mix_l[:n] = [a + b for a, b in zip(mix_l, vl)]
        mix_r[:n] = [a + b for a, b in zip(mix_r, vr)]
    return mix_l, mix_r


def render_note(sf: SoundFont, preset: Preset, key: int, vel: int = 100,
                duration: float = 2.0, release_at: float = None,
                use_cache: bool = True,
                bend_semitones: float = 0.0, cancel=None) -> bytes:
    """渲染一个音符为 WAV 字节（立体声 44.1kHz 16 位）。默认走缓存：
    同预设/键位/力度桶重复弹奏直接返回，不重渲染。"""
    if use_cache:
        cached = note_cache.get(sf, preset, key, vel, duration, release_at,
                                bend_semitones)
        if cached is not None:
            return cached
    total = int(duration * OUT_RATE)
    mix_l, mix_r = _mix_voices(sf, preset, key, _vel_bucket(vel),
                               duration, release_at, total, bend_semitones,
                               cancel=cancel)
    wav = _mix_to_wav(mix_l, mix_r, total)
    if use_cache:
        note_cache.put(sf, preset, key, vel, duration, release_at, wav,
                       bend_semitones)
    return wav


def _steal_voices(notes: list, max_voices: int = MAX_VOICES) -> list:
    """复音上限：同时发声超过上限时，截断最旧的音符（voice stealing）。"""
    ordered = sorted(notes, key=lambda n: n[0])
    result = []
    active = []  # result 中的下标，按开始时间排序
    for start, key, vel, dur in ordered:
        active = [i for i in active if result[i][0] + result[i][3] > start]
        while len(active) >= max_voices:
            oldest = active.pop(0)
            s, k, v, _d = result[oldest]
            result[oldest] = (s, k, v, max(0.01, start - s))
        result.append((start, key, vel, dur))
        active.append(len(result) - 1)
    return result


def render_notes(sf: SoundFont, preset: Preset, notes: list,
                 tail: float = 0.5, bend_semitones: float = 0.0) -> bytes:
    """notes: [(start_sec, key, vel, dur_sec)]，渲染成一段 WAV（钢琴卷帘用）。
    同时发声上限 MAX_VOICES，超出抢最旧声部。"""
    if not notes:
        return _mix_to_wav([], [])
    notes = _steal_voices(notes)
    end = max(s + d for s, _k, _v, d in notes) + tail
    total = int(end * OUT_RATE)
    mix_l = [0.0] * total
    mix_r = [0.0] * total
    for start, key, vel, dur in notes:
        offset = int(start * OUT_RATE)
        span = min(total - offset, int((dur + tail) * OUT_RATE))
        if span <= 0:
            continue
        vl, vr = _mix_voices(sf, preset, key, vel, dur + tail, dur, span,
                             bend_semitones)
        seg_l = mix_l[offset:offset + span]
        seg_r = mix_r[offset:offset + span]
        mix_l[offset:offset + span] = [a + b for a, b in zip(seg_l, vl)]
        mix_r[offset:offset + span] = [a + b for a, b in zip(seg_r, vr)]
    return _mix_to_wav(mix_l, mix_r)


def render_sample(sf: SoundFont, sample_index: int) -> bytes:
    """单个采样原样播放（按其采样率输出 WAV）。"""
    sh = sf.samples[sample_index]
    data = sf.read_sample(sample_index)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sh.sample_rate or OUT_RATE)
        wf.writeframes(data.tobytes())
    return buf.getvalue()


def _mix_to_wav(mix_l, mix_r, total: int = None) -> bytes:
    have = min(len(mix_l), len(mix_r))
    n = have if total is None else total
    peak = 0.0
    if have:
        peak = max(max(map(abs, mix_l[:have])),
                   max(map(abs, mix_r[:have])))
    # scale 保证 |v*scale| <= 0.95*32767，转换时无需逐点钳制
    scale = (0.95 / peak if peak > 0.95 else 1.0) * 32767.0
    frames = array("h", bytes(4 * n))
    frames[0:2 * have:2] = array("h", [int(v * scale) for v in mix_l[:have]])
    frames[1:2 * have:2] = array("h", [int(v * scale) for v in mix_r[:have]])
    if sys.byteorder == "big":
        frames.byteswap()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(OUT_RATE)
        wf.writeframes(frames.tobytes())
    return buf.getvalue()


# ---------- FluidSynth（Windows 包内附，源码运行可选） ----------
class FluidSynth:
    """通过 ctypes 调用 FluidSynth 库。优先找随包分发的 DLL
    （exe 同目录 / _MEIPASS / fluidsynth 子目录），找不到再找系统库。
    都没有时 available=False，调用方回退到纯 Python 合成。"""

    _LIB_NAMES = ("libfluidsynth-3.dll", "fluidsynth.dll", "libfluidsynth.dll",
                  "libfluidsynth.so.3", "libfluidsynth.so",
                  "libfluidsynth.dylib", "fluidsynth")

    @staticmethod
    def _bundled_dirs():
        dirs = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            dirs += [meipass, os.path.join(meipass, "fluidsynth")]
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        dirs += [exe_dir, os.path.join(exe_dir, "fluidsynth"),
                 os.path.join(exe_dir, "_internal"),
                 os.path.join(exe_dir, "_internal", "fluidsynth")]
        pkg_dir = os.path.dirname(os.path.abspath(__file__))
        dirs += [os.path.join(pkg_dir, "..", "fluidsynth"),
                 os.path.join(os.getcwd(), "fluidsynth")]
        seen, out = set(), []
        for d in dirs:
            d = os.path.normpath(d)
            if d not in seen:
                seen.add(d)
                out.append(d)
        return out

    def _load_library(self):
        # 1) 随包 DLL（Windows 安装包内附 FluidSynth 官方二进制）
        for directory in self._bundled_dirs():
            for name in self._LIB_NAMES:
                path = os.path.join(directory, name)
                if os.path.isfile(path):
                    if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
                        try:
                            os.add_dll_directory(directory)
                        except OSError:
                            pass
                    try:
                        return ctypes.CDLL(path)
                    except OSError:
                        continue
        # 2) 系统库
        for name in self._LIB_NAMES:
            try:
                return ctypes.CDLL(name)
            except OSError:
                continue
        return None

    def __init__(self):
        self.settings = None
        self.synth = None
        self.driver = None
        self.fonts = {}      # 名称 -> sfont id（"original" / "edited"）
        self.lib = self._load_library()
        if self.lib is None:
            return
        try:
            lib = self.lib
            self._declare(lib)
            self.settings = lib.new_fluid_settings()
            lib.fluid_settings_setint(self.settings, b"audio.period-size", 512)
            lib.fluid_settings_setint(self.settings, b"synth.polyphony", 256)
            lib.fluid_settings_setnum(self.settings, b"synth.sample-rate",
                                      OUT_RATE)
            # 默认增益 0.2 听起来太小
            lib.fluid_settings_setnum(self.settings, b"synth.gain", 0.6)
            self.synth = lib.new_fluid_synth(self.settings)
            self.driver = lib.new_fluid_audio_driver(self.settings, self.synth)
        except Exception:
            self.close()
            return
        if not self.driver:    # 打不开音频设备：不能当作可用，否则完全没声
            self.close()

    @staticmethod
    def _declare(lib):
        """声明指针类型：64 位下缺省按 32 位 int 传指针会失败或截断。"""
        P, I, S = ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p
        for name, res, args in (
                ("new_fluid_settings", P, []),
                ("new_fluid_synth", P, [P]),
                ("new_fluid_audio_driver", P, [P, P]),
                ("delete_fluid_settings", None, [P]),
                ("delete_fluid_synth", None, [P]),
                ("delete_fluid_audio_driver", None, [P]),
                ("fluid_settings_setint", I, [P, S, I]),
                ("fluid_settings_setnum", I, [P, S, ctypes.c_double]),
                ("fluid_synth_sfload", I, [P, S, I]),
                ("fluid_synth_sfunload", I, [P, I, I]),
                ("fluid_synth_program_select", I, [P, I, I, I, I]),
                ("fluid_synth_noteon", I, [P, I, I, I]),
                ("fluid_synth_noteoff", I, [P, I, I]),
                ("fluid_synth_all_notes_off", I, [P, I]),
                ("fluid_synth_all_sounds_off", I, [P, I]),
                ("fluid_synth_pitch_bend", I, [P, I, I])):
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = res, args

    @property
    def available(self) -> bool:
        return self.lib is not None and bool(self.synth)

    def load(self, path: str, name: str = "original") -> bool:
        if not self.available:
            return False
        self.unload(name)
        sfid = self.lib.fluid_synth_sfload(self.synth, path.encode("utf-8"), 0)
        if sfid == -1:
            return False
        self.fonts[name] = sfid
        return True

    def unload(self, name: str = None) -> None:
        for key in [name] if name else list(self.fonts):
            sfid = self.fonts.pop(key, None)
            if sfid is not None and self.available:
                self.lib.fluid_synth_sfunload(self.synth, sfid, 0)

    def program_select(self, bank: int, patch: int, name: str = "original",
                       channel: int = 0) -> None:
        if self.available and name in self.fonts:
            self.lib.fluid_synth_program_select(
                self.synth, channel, self.fonts[name], bank, patch)

    def note_on(self, key: int, vel: int, channel: int = 0) -> None:
        if self.available:
            self.lib.fluid_synth_noteon(self.synth, channel, key, vel)

    def note_off(self, key: int, channel: int = 0) -> None:
        if self.available:
            self.lib.fluid_synth_noteoff(self.synth, channel, key)

    def all_notes_off(self, channel: int = 0, hard: bool = False) -> None:
        if self.available:
            fn = (self.lib.fluid_synth_all_sounds_off if hard
                  else self.lib.fluid_synth_all_notes_off)
            fn(self.synth, channel)

    def pitch_bend(self, value: int, channel: int = 0) -> None:
        """value: -8192..8191，0 为中心。"""
        if self.available:
            self.lib.fluid_synth_pitch_bend(
                self.synth, channel, max(0, min(16383, int(value) + 8192)))

    def close(self) -> None:
        if self.lib is None:
            return
        try:
            if self.driver:
                self.lib.delete_fluid_audio_driver(self.driver)
            if self.synth:
                self.lib.delete_fluid_synth(self.synth)
            if self.settings:
                self.lib.delete_fluid_settings(self.settings)
        except Exception:
            pass
        self.driver = self.synth = self.settings = self.lib = None
        self.fonts = {}
