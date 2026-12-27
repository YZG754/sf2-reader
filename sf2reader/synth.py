"""试音合成：优先 FluidSynth（ctypes，若系统装了），否则纯 Python 回退合成。
回退合成：按预设→乐器区域匹配键位/力度，采样变调重采样（线性插值），
音量包络 ADSR（timecents）、衰减、声像、循环。输出 16 位立体声 WAV 字节。
"""
from __future__ import annotations

import ctypes
import io
import math
import struct
import wave
from array import array

from .model import (
    GEN_ATTACK_VOL_ENV, GEN_COARSE_TUNE, GEN_DECAY_VOL_ENV, GEN_DELAY_VOL_ENV,
    GEN_END_ADDRS_COARSE, GEN_END_ADDRS_OFFSET, GEN_ENDLOOP_ADDRS_OFFSET,
    GEN_ENDLOOP_COARSE, GEN_FINE_TUNE, GEN_HOLD_VOL_ENV, GEN_INITIAL_ATTENUATION,
    GEN_INSTRUMENT, GEN_KEYNUM, GEN_OVERRIDING_ROOT_KEY, GEN_PAN,
    GEN_RELEASE_VOL_ENV, GEN_SAMPLE_ID, GEN_SAMPLE_MODES, GEN_SCALE_TUNING,
    GEN_START_ADDRS_COARSE, GEN_START_ADDRS_OFFSET, GEN_STARTLOOP_ADDRS_OFFSET,
    GEN_STARTLOOP_COARSE, GEN_SUSTAIN_VOL_ENV, GEN_VELOCITY, Preset,
)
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
                         GEN_COARSE_TUNE):
                if oper in p_gens and oper in merged:
                    merged[oper] = merged[oper] + p_gens[oper]
                elif oper in p_gens:
                    merged[oper] = p_gens[oper]
            voices.append((sg.amount, merged))
    return voices


def _render_voice(sf, sample_index, gens, key, vel, duration, release_at):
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
    if root >= 128:
        root = sh.original_pitch
    fixed_key = gens.get(GEN_KEYNUM, -1)
    play_key = fixed_key if 0 <= fixed_key <= 127 else key
    scale = gens.get(GEN_SCALE_TUNING, 100) / 100.0
    semis = ((play_key - root) * scale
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
    out_l = array("f", bytes(4 * total))
    out_r = array("f", bytes(4 * total))
    pos = float(src_start)
    env_level_at_release = None
    for n in range(total):
        t = n / OUT_RATE
        # 包络
        if t < delay:
            env = 0.0
        elif t < delay + attack:
            env = (t - delay) / attack
        elif t < delay + attack + hold:
            env = 1.0
        elif decay > 0 and t < delay + attack + hold + decay:
            frac = (t - delay - attack - hold) / decay
            env = 1.0 + (sustain - 1.0) * frac
        else:
            env = sustain
        if release_at is not None and t >= release_at:
            if env_level_at_release is None:
                env_level_at_release = env
            rt = (t - release_at) / release
            if rt >= 1.0:
                break
            env = env_level_at_release * (1.0 - rt)
        # 采样位置
        if pos >= src_end:
            if has_loop and (loop_mode == 1 or release_at is None or t < release_at):
                pos = loop_start + (pos - loop_end) % max(1, loop_end - loop_start)
            else:
                break
        i = int(pos)
        frac = pos - i
        s0 = data[i] if i < len(data) else 0
        s1 = data[i + 1] if i + 1 < len(data) else s0
        sample = (s0 + (s1 - s0) * frac) / 32768.0
        out_l[n] = sample * env * gain_l
        out_r[n] = sample * env * gain_r
        pos += step
        if has_loop and pos >= loop_end and loop_mode == 1:
            pos = loop_start + (pos - loop_end)
    return out_l, out_r


def render_note(sf: SoundFont, preset: Preset, key: int, vel: int = 100,
                duration: float = 2.0, release_at: float = None) -> bytes:
    """渲染一个音符为 WAV 字节（立体声 44.1kHz 16 位）。"""
    voices = find_voices(sf, preset, key, vel)
    total = int(duration * OUT_RATE)
    mix_l = array("f", bytes(4 * total))
    mix_r = array("f", bytes(4 * total))
    for sample_index, gens in voices:
        rendered = _render_voice(sf, sample_index, gens, key, vel, duration, release_at)
        if rendered is None:
            continue
        vl, vr = rendered
        for n in range(total):
            mix_l[n] += vl[n]
            mix_r[n] += vr[n]
    return _mix_to_wav(mix_l, mix_r)


def render_notes(sf: SoundFont, preset: Preset, notes: list,
                 tail: float = 0.5) -> bytes:
    """notes: [(start_sec, key, vel, dur_sec)]，渲染成一段 WAV（钢琴卷帘用）。"""
    if not notes:
        return _mix_to_wav(array("f"), array("f"))
    end = max(s + d for s, _k, _v, d in notes) + tail
    total = int(end * OUT_RATE)
    mix_l = array("f", bytes(4 * total))
    mix_r = array("f", bytes(4 * total))
    for start, key, vel, dur in notes:
        voices = find_voices(sf, preset, key, vel)
        offset = int(start * OUT_RATE)
        for sample_index, gens in voices:
            rendered = _render_voice(sf, sample_index, gens, key, vel,
                                     dur + tail, release_at=dur)
            if rendered is None:
                continue
            vl, vr = rendered
            for n in range(len(vl)):
                if offset + n < total:
                    mix_l[offset + n] += vl[n]
                    mix_r[offset + n] += vr[n]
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


def _mix_to_wav(mix_l, mix_r) -> bytes:
    frames = bytearray()
    peak = 0.0
    for v in mix_l:
        peak = max(peak, abs(v))
    for v in mix_r:
        peak = max(peak, abs(v))
    scale = 0.95 / peak if peak > 0.95 else 1.0
    for l, r in zip(mix_l, mix_r):
        frames += struct.pack(
            "<hh",
            max(-32768, min(32767, int(l * scale * 32767))),
            max(-32768, min(32767, int(r * scale * 32767))))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(OUT_RATE)
        wf.writeframes(bytes(frames))
    return buf.getvalue()


# ---------- FluidSynth（可选） ----------
class FluidSynth:
    """通过 ctypes 调用系统 FluidSynth 库。找不到库时 available=False，
    调用方应回退到纯 Python 合成。"""

    _LIB_NAMES = ("fluidsynth", "libfluidsynth.so.3", "libfluidsynth.so",
                  "libfluidsynth.dylib", "fluidsynth.dll", "libfluidsynth-3.dll")

    def __init__(self):
        self.lib = None
        self.settings = None
        self.synth = None
        self.driver = None
        self.sfid = -1
        for name in self._LIB_NAMES:
            try:
                self.lib = ctypes.CDLL(name)
                break
            except OSError:
                continue
        if self.lib is None:
            return
        try:
            lib = self.lib
            lib.new_fluid_settings.restype = ctypes.c_void_p
            lib.new_fluid_synth.restype = ctypes.c_void_p
            lib.new_fluid_audio_driver.restype = ctypes.c_void_p
            self.settings = lib.new_fluid_settings()
            self.synth = lib.new_fluid_synth(self.settings)
            self.driver = lib.new_fluid_audio_driver(self.settings, self.synth)
        except Exception:
            self.lib = None

    @property
    def available(self) -> bool:
        return self.lib is not None and self.synth is not None

    def load(self, path: str) -> bool:
        if not self.available:
            return False
        self.sfid = self.lib.fluid_synth_sfload(
            self.synth, path.encode("utf-8"), 1)
        return self.sfid != -1

    def program_select(self, bank: int, patch: int) -> None:
        if self.available and self.sfid != -1:
            self.lib.fluid_synth_program_select(self.synth, 0, self.sfid, bank, patch)

    def note_on(self, key: int, vel: int) -> None:
        if self.available:
            self.lib.fluid_synth_noteon(self.synth, 0, key, vel)

    def note_off(self, key: int) -> None:
        if self.available:
            self.lib.fluid_synth_noteoff(self.synth, 0, key)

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
        self.lib = None
