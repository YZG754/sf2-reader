"""SF2 数据模型与生成器（generator）常量。纯 Python，无 GUI 依赖。"""
from __future__ import annotations

import copy

from .i18n import tr
from dataclasses import dataclass, field

# 生成器编号（SF2 规范）
GEN_START_ADDRS_OFFSET = 0
GEN_END_ADDRS_OFFSET = 1
GEN_STARTLOOP_ADDRS_OFFSET = 2
GEN_ENDLOOP_ADDRS_OFFSET = 3
GEN_START_ADDRS_COARSE = 4
GEN_MOD_LFO_TO_PITCH = 5
GEN_VIB_LFO_TO_PITCH = 6
GEN_MOD_ENV_TO_PITCH = 7
GEN_INITIAL_FILTER_FC = 8
GEN_INITIAL_FILTER_Q = 9
GEN_MOD_LFO_TO_FILTER_FC = 10
GEN_MOD_ENV_TO_FILTER_FC = 11
GEN_END_ADDRS_COARSE = 12
GEN_MOD_LFO_TO_VOLUME = 13
GEN_CHORUS_SEND = 15
GEN_REVERB_SEND = 16
GEN_PAN = 17
GEN_DELAY_MOD_LFO = 21
GEN_FREQ_MOD_LFO = 22
GEN_DELAY_VIB_LFO = 23
GEN_FREQ_VIB_LFO = 24
GEN_DELAY_MOD_ENV = 25
GEN_ATTACK_MOD_ENV = 26
GEN_HOLD_MOD_ENV = 27
GEN_DECAY_MOD_ENV = 28
GEN_SUSTAIN_MOD_ENV = 29
GEN_RELEASE_MOD_ENV = 30
GEN_KEYNUM_TO_MOD_ENV_HOLD = 31
GEN_KEYNUM_TO_MOD_ENV_DECAY = 32
GEN_DELAY_VOL_ENV = 33
GEN_ATTACK_VOL_ENV = 34
GEN_HOLD_VOL_ENV = 35
GEN_DECAY_VOL_ENV = 36
GEN_SUSTAIN_VOL_ENV = 37
GEN_RELEASE_VOL_ENV = 38
GEN_KEYNUM_TO_VOL_ENV_HOLD = 39
GEN_KEYNUM_TO_VOL_ENV_DECAY = 40
GEN_INSTRUMENT = 41
GEN_KEY_RANGE = 43
GEN_VEL_RANGE = 44
GEN_STARTLOOP_COARSE = 45
GEN_KEYNUM = 46
GEN_VELOCITY = 47
GEN_INITIAL_ATTENUATION = 48
GEN_ENDLOOP_COARSE = 50
GEN_COARSE_TUNE = 51
GEN_FINE_TUNE = 52
GEN_SAMPLE_ID = 53
GEN_SAMPLE_MODES = 54
GEN_SCALE_TUNING = 56
GEN_EXCLUSIVE_CLASS = 57
GEN_OVERRIDING_ROOT_KEY = 58

GEN_NAMES = {
    0: "采样起始偏移", 1: "采样结束偏移", 2: "循环起始偏移", 3: "循环结束偏移",
    4: "采样起始粗偏移", 5: "调制LFO→音高", 6: "颤音LFO→音高", 7: "调制包络→音高",
    8: "滤波截止频率", 9: "滤波Q", 10: "调制LFO→滤波", 11: "调制包络→滤波",
    12: "采样结束粗偏移", 13: "调制LFO→音量", 15: "合唱发送", 16: "混响发送",
    17: "声像", 21: "调制LFO延迟", 22: "调制LFO频率", 23: "颤音LFO延迟",
    24: "颤音LFO频率", 25: "调制包络延迟", 26: "调制包络起音", 27: "调制包络保持",
    28: "调制包络衰减", 29: "调制包络延音", 30: "调制包络释音",
    31: "键位→调制包络保持", 32: "键位→调制包络衰减",
    33: "音量包络延迟", 34: "音量包络起音", 35: "音量包络保持",
    36: "音量包络衰减", 37: "音量包络延音", 38: "音量包络释音",
    39: "键位→音量包络保持", 40: "键位→音量包络衰减",
    41: "乐器", 43: "键位范围", 44: "力度范围", 45: "循环起始粗偏移",
    46: "固定键位", 47: "固定力度", 48: "初始衰减", 50: "循环结束粗偏移",
    51: "粗调(半音)", 52: "微调(音分)", 53: "采样", 54: "采样模式",
    56: "音阶调谐", 57: "独占组", 58: "根音覆盖",
}

RANGE_GENS = {GEN_KEY_RANGE, GEN_VEL_RANGE}


@dataclass
class Generator:
    oper: int
    amount: int = 0  # 有符号 16 位；范围型时 lo/hi 有效

    @property
    def lo(self) -> int:
        return self.amount & 0xFF

    @property
    def hi(self) -> int:
        return (self.amount >> 8) & 0xFF

    @classmethod
    def make_range(cls, oper: int, lo: int, hi: int) -> "Generator":
        lo = max(0, min(127, int(lo)))
        hi = max(0, min(127, int(hi)))
        if hi < lo:
            lo, hi = hi, lo
        return cls(oper, lo | (hi << 8))

    def describe(self) -> str:
        key = f"gen_{self.oper}"
        name = tr(key) if key != tr(key) else tr("gen_unknown", n=self.oper)
        if self.oper in RANGE_GENS:
            return f"{name}: {self.lo}–{self.hi}"
        return f"{name}: {self.amount}"


@dataclass
class Zone:
    generators: list = field(default_factory=list)   # list[Generator]
    modulators: list = field(default_factory=list)   # list[bytes] 每条 10 字节原样保留

    def gen(self, oper: int, default=None):
        for g in self.generators:
            if g.oper == oper:
                return g
        return default

    def gen_amount(self, oper: int, default: int = 0) -> int:
        g = self.gen(oper)
        return g.amount if g is not None else default

    def set_gen(self, oper: int, amount: int) -> None:
        g = self.gen(oper)
        if g is None:
            self.generators.append(Generator(oper, int(amount)))
        else:
            g.amount = int(amount)

    def set_range(self, oper: int, lo: int, hi: int) -> None:
        g = Generator.make_range(oper, lo, hi)
        old = self.gen(oper)
        if old is None:
            self.generators.append(g)
        else:
            old.amount = g.amount

    def remove_gen(self, oper: int) -> None:
        self.generators = [g for g in self.generators if g.oper != oper]

    @property
    def key_range(self) -> tuple:
        g = self.gen(GEN_KEY_RANGE)
        return (g.lo, g.hi) if g is not None else (0, 127)

    @property
    def vel_range(self) -> tuple:
        g = self.gen(GEN_VEL_RANGE)
        return (g.lo, g.hi) if g is not None else (0, 127)

    def clone(self) -> "Zone":
        return copy.deepcopy(self)


@dataclass
class Preset:
    name: str
    bank: int
    patch: int
    zones: list = field(default_factory=list)  # list[Zone]
    library: int = 0
    genre: int = 0
    morphology: int = 0

    def instrument_indices(self) -> list:
        out = []
        for z in self.zones:
            g = z.gen(GEN_INSTRUMENT)
            if g is not None and g.amount not in out:
                out.append(g.amount)
        return out


@dataclass
class Instrument:
    name: str
    zones: list = field(default_factory=list)

    def sample_indices(self) -> list:
        out = []
        for z in self.zones:
            g = z.gen(GEN_SAMPLE_ID)
            if g is not None and g.amount not in out:
                out.append(g.amount)
        return out


@dataclass
class SampleHeader:
    name: str
    start: int
    end: int
    start_loop: int
    end_loop: int
    sample_rate: int
    original_pitch: int
    pitch_correction: int
    sample_link: int = 0
    sample_type: int = 1  # 1=mono,2=right,4=left,8=linked, 0x8000 ROM

    @property
    def length(self) -> int:
        return max(0, self.end - self.start)

    @property
    def is_rom(self) -> bool:
        return bool(self.sample_type & 0x8000)
