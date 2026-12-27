"""SF2 生成器参数的人类单位换算（纯 Python，无 GUI 依赖）。

换算公式按 SoundFont 2.04 规范 §8.1.3：
- timecents（包络/LFO 延迟时间）：秒 = 2^(tc/1200)，0 tc = 1 秒，
  -12000 tc ≈ 0.98 ms（规范下限，近似 1 ms）。
- centibels（初始衰减/延音衰减/滤波 Q）：dB = cB / 10，100 cB = 10 dB。
- 声像 pan：单位 0.1%，-500 = 左 50%，0 = 中央，500 = 右 50%。
- 绝对音分（滤波截止/LFO 频率）：Hz = 8.176 × 2^(cents/1200)
  （0 音分 = C-1 的 8.176 Hz；13500 音分 ≈ 19.9 kHz）。
- 合唱/混响发送：单位 0.1%，1000 = 100%。
- 粗调单位半音、微调单位音分（100 音分 = 1 半音）。
"""
from __future__ import annotations

import math

from .i18n import tr
from .model import (
    GEN_ATTACK_MOD_ENV, GEN_ATTACK_VOL_ENV, GEN_CHORUS_SEND, GEN_COARSE_TUNE,
    GEN_DECAY_MOD_ENV, GEN_DECAY_VOL_ENV, GEN_DELAY_MOD_ENV, GEN_DELAY_MOD_LFO,
    GEN_DELAY_VIB_LFO, GEN_DELAY_VOL_ENV, GEN_EXCLUSIVE_CLASS, GEN_FINE_TUNE,
    GEN_FREQ_MOD_LFO, GEN_FREQ_VIB_LFO, GEN_HOLD_MOD_ENV, GEN_HOLD_VOL_ENV,
    GEN_INITIAL_ATTENUATION, GEN_INITIAL_FILTER_FC, GEN_INITIAL_FILTER_Q,
    GEN_INSTRUMENT, GEN_KEYNUM, GEN_KEYNUM_TO_MOD_ENV_DECAY,
    GEN_KEYNUM_TO_MOD_ENV_HOLD, GEN_KEYNUM_TO_VOL_ENV_DECAY,
    GEN_KEYNUM_TO_VOL_ENV_HOLD, GEN_MOD_ENV_TO_FILTER_FC,
    GEN_MOD_ENV_TO_PITCH, GEN_MOD_LFO_TO_FILTER_FC, GEN_MOD_LFO_TO_PITCH,
    GEN_MOD_LFO_TO_VOLUME, GEN_OVERRIDING_ROOT_KEY, GEN_PAN,
    GEN_RELEASE_MOD_ENV, GEN_RELEASE_VOL_ENV, GEN_REVERB_SEND, GEN_SAMPLE_ID,
    GEN_SAMPLE_MODES, GEN_SCALE_TUNING, GEN_SUSTAIN_MOD_ENV,
    GEN_SUSTAIN_VOL_ENV, GEN_VELOCITY, GEN_VIB_LFO_TO_PITCH, RANGE_GENS,
)

# ---------- 基本换算 ----------

def timecents_to_seconds(tc: float) -> float:
    """timecents → 秒。低于规范下限 -12000 时按 -12000 计（≈0.98 ms）。"""
    return 2.0 ** (max(-12000.0, float(tc)) / 1200.0)


def seconds_to_timecents(seconds: float) -> float:
    if seconds <= 0:
        return -12000.0
    return max(-12000.0, 1200.0 * math.log2(seconds))


def centibels_to_db(cb: float) -> float:
    return cb / 10.0


def db_to_centibels(db: float) -> float:
    return db * 10.0


def pan_to_percent(pan: float) -> float:
    """声像原始值 → 百分比（-50 左 … 0 中央 … +50 右）。"""
    return max(-500.0, min(500.0, float(pan))) / 10.0


def absolute_cents_to_hz(cents: float) -> float:
    return 8.176 * (2.0 ** (float(cents) / 1200.0))


def hz_to_absolute_cents(hz: float) -> float:
    if hz <= 0:
        return -12000.0
    return 1200.0 * math.log2(hz / 8.176)


# ---------- 人类可读格式化 ----------

def format_seconds(seconds: float) -> str:
    if seconds < 0.001:
        return f"{seconds * 1000:.2f} ms"
    if seconds < 1.0:
        ms = seconds * 1000
        return f"{ms:.0f} ms" if ms >= 10 else f"{ms:.1f} ms"
    return f"{seconds:.2f} s" if seconds < 10 else f"{seconds:.1f} s"


def format_timecents(tc: float) -> str:
    return format_seconds(timecents_to_seconds(tc))


def format_centibels(cb: float) -> str:
    return f"{centibels_to_db(cb):.1f} dB"


def format_pan(pan: float) -> str:
    pct = pan_to_percent(pan)
    if abs(pct) < 0.05:
        return "C"
    side = "L" if pct < 0 else "R"
    value = abs(pct)
    text = f"{value:.0f}" if value == int(value) else f"{value:.1f}"
    return f"{side} {text}%"


def format_hz(hz: float) -> str:
    if hz >= 1000:
        return f"{hz / 1000:.2f} kHz" if hz < 10000 else f"{hz / 1000:.1f} kHz"
    return f"{hz:.1f} Hz" if hz < 100 else f"{hz:.0f} Hz"


def format_absolute_cents(cents: float) -> str:
    return format_hz(absolute_cents_to_hz(cents))


_NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def note_name(key: int) -> str:
    if not 0 <= key <= 127:
        return str(key)
    return f"{_NOTE_NAMES[key % 12]}{key // 12 - 1}"


_TIME_GENS = {
    GEN_DELAY_MOD_LFO, GEN_DELAY_VIB_LFO,
    GEN_DELAY_MOD_ENV, GEN_ATTACK_MOD_ENV, GEN_HOLD_MOD_ENV,
    GEN_DECAY_MOD_ENV, GEN_RELEASE_MOD_ENV,
    GEN_DELAY_VOL_ENV, GEN_ATTACK_VOL_ENV, GEN_HOLD_VOL_ENV,
    GEN_DECAY_VOL_ENV, GEN_RELEASE_VOL_ENV,
}
_DB_GENS = {
    GEN_INITIAL_ATTENUATION, GEN_SUSTAIN_MOD_ENV, GEN_SUSTAIN_VOL_ENV,
    GEN_INITIAL_FILTER_Q, GEN_MOD_LFO_TO_VOLUME,
}
_CENTS_GENS = {
    GEN_MOD_LFO_TO_PITCH, GEN_VIB_LFO_TO_PITCH, GEN_MOD_ENV_TO_PITCH,
    GEN_MOD_LFO_TO_FILTER_FC, GEN_MOD_ENV_TO_FILTER_FC, GEN_FINE_TUNE,
}
_HZ_GENS = {GEN_INITIAL_FILTER_FC, GEN_FREQ_MOD_LFO, GEN_FREQ_VIB_LFO}
_SEND_GENS = {GEN_CHORUS_SEND, GEN_REVERB_SEND}
_KEY_TIME_GENS = {
    GEN_KEYNUM_TO_MOD_ENV_HOLD, GEN_KEYNUM_TO_MOD_ENV_DECAY,
    GEN_KEYNUM_TO_VOL_ENV_HOLD, GEN_KEYNUM_TO_VOL_ENV_DECAY,
}
_OFFSET_GENS = {0, 1, 2, 3, 45, 50}          # 以采样点计
_COARSE_OFFSET_GENS = {4, 12}                # 以 32768 采样点计


def human_value(oper: int, amount: int, sf=None) -> str:
    """把一个生成器原始值格式化成人类单位（不含参数名）。"""
    if oper in RANGE_GENS:
        lo, hi = amount & 0xFF, (amount >> 8) & 0xFF
        if oper == 43:   # 键位范围带音名
            return f"{lo}–{hi} ({note_name(lo)}–{note_name(hi)})"
        return f"{lo}–{hi}"
    if oper in _TIME_GENS:
        return f"{format_timecents(amount)} ({amount} tc)"
    if oper in _DB_GENS:
        return f"{format_centibels(amount)} ({amount} cB)"
    if oper in _HZ_GENS:
        return f"{format_absolute_cents(amount)} ({amount}¢)"
    if oper in _CENTS_GENS:
        return f"{amount:+d}¢" if amount else "0¢"
    if oper == GEN_PAN:
        return f"{format_pan(amount)} ({amount})"
    if oper in _SEND_GENS:
        return f"{amount / 10:.1f}% ({amount})"
    if oper == GEN_COARSE_TUNE:
        return f"{amount:+d} st" if amount else "0 st"
    if oper == GEN_SCALE_TUNING:
        return f"{amount}¢/key"
    if oper in _KEY_TIME_GENS:
        return f"{amount} tc/key"
    if oper in (GEN_KEYNUM, GEN_OVERRIDING_ROOT_KEY):
        return f"{amount} ({note_name(amount)})" if 0 <= amount <= 127 \
            else str(amount)
    if oper == GEN_VELOCITY:
        return str(amount)
    if oper == GEN_SAMPLE_MODES:
        key = {0: "sample_mode_none", 1: "sample_mode_loop",
               2: "sample_mode_unused", 3: "sample_mode_loop_release"}.get(
                   amount & 3)
        return tr(key) if key else str(amount)
    if oper == GEN_INSTRUMENT:
        if sf is not None and 0 <= amount < len(sf.instruments):
            return f"#{amount} {sf.instruments[amount].name}"
        return f"#{amount}"
    if oper == GEN_SAMPLE_ID:
        if sf is not None and 0 <= amount < len(sf.samples):
            return f"#{amount} {sf.samples[amount].name}"
        return f"#{amount}"
    if oper in _OFFSET_GENS:
        return f"{amount} smp"
    if oper in _COARSE_OFFSET_GENS:
        return f"{amount} ×32768 smp"
    if oper == GEN_EXCLUSIVE_CLASS:
        return str(amount)
    return str(amount)


def describe_generator(oper: int, amount: int, sf=None) -> str:
    """「参数名: 人类单位值」，如「音量包络起音: 12 ms (-7800 tc)」。
    乐器/采样引用在给了 sf 时显示名称。"""
    key = f"gen_{oper}"
    name = tr(key) if tr(key) != key else tr("gen_unknown", n=oper)
    return f"{name}: {human_value(oper, amount, sf)}"


# ---------- 规范默认值与有效值（全局区域继承） ----------

# SF2 规范 §8.1.3 默认值（范围型为打包的 lo|hi<<8）
GEN_DEFAULTS = {
    0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 0, 7: 0,
    GEN_INITIAL_FILTER_FC: 13500, GEN_INITIAL_FILTER_Q: 0,
    10: 0, 11: 0, 12: 0, 13: 0, 15: 0, 16: 0, GEN_PAN: 0,
    GEN_DELAY_MOD_LFO: -12000, GEN_FREQ_MOD_LFO: 0,
    GEN_DELAY_VIB_LFO: -12000, GEN_FREQ_VIB_LFO: 0,
    GEN_DELAY_MOD_ENV: -12000, GEN_ATTACK_MOD_ENV: -12000,
    GEN_HOLD_MOD_ENV: -12000, GEN_DECAY_MOD_ENV: -12000,
    GEN_SUSTAIN_MOD_ENV: 0, GEN_RELEASE_MOD_ENV: -12000,
    31: 0, 32: 0,
    GEN_DELAY_VOL_ENV: -12000, GEN_ATTACK_VOL_ENV: -12000,
    GEN_HOLD_VOL_ENV: -12000, GEN_DECAY_VOL_ENV: -12000,
    GEN_SUSTAIN_VOL_ENV: 0, GEN_RELEASE_VOL_ENV: -12000,
    39: 0, 40: 0,
    43: 0 | (127 << 8), 44: 0 | (127 << 8),
    45: 0, 46: -1, 47: -1, GEN_INITIAL_ATTENUATION: 0, 50: 0,
    GEN_COARSE_TUNE: 0, GEN_FINE_TUNE: 0, GEN_SAMPLE_MODES: 0,
    GEN_SCALE_TUNING: 100, GEN_EXCLUSIVE_CLASS: 0,
    GEN_OVERRIDING_ROOT_KEY: -1,
}

# 有效值来源
SOURCE_OWN = "own"              # 区域自己写的
SOURCE_INHERITED = "inherited"  # 继承全局区域
SOURCE_DEFAULT = "default"      # 规范默认值


def global_zone(zones, ref_oper: int):
    """区域列表里的全局区域：第一个没有乐器/采样引用的区域。"""
    for zone in zones:
        if zone.gen(ref_oper) is None:
            return zone
    return None


def effective_generators(zones, zone, ref_oper: int) -> dict:
    """解析某区域的全部有效生成器值。
    返回 {oper: (amount, source)}，source 为 own/inherited/default。
    包含 GEN_DEFAULTS 里的全部参数，以及区域/全局里实际出现的其它参数。"""
    glob = global_zone(zones, ref_oper)
    out = {oper: (amount, SOURCE_DEFAULT)
           for oper, amount in GEN_DEFAULTS.items()}
    if glob is not None and glob is not zone:
        for g in glob.generators:
            out[g.oper] = (g.amount, SOURCE_INHERITED)
    for g in zone.generators:
        out[g.oper] = (g.amount, SOURCE_OWN)
    return out


def effective_value(zones, zone, ref_oper: int, oper: int):
    """单个参数的有效值 (amount, source)。"""
    return effective_generators(zones, zone, ref_oper).get(
        oper, (0, SOURCE_DEFAULT))
