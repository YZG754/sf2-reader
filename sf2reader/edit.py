"""编辑模型：预设/乐器区域/采样的修改操作 + 撤销/重做。
每次操作前深拷贝快照，撤销即恢复快照（模型不大，几百 MB 文件的 pdta 也只有 MB 级）。"""
from __future__ import annotations

import copy

from .model import (
    GEN_FINE_TUNE, GEN_INITIAL_ATTENUATION, GEN_INSTRUMENT, GEN_KEY_RANGE, GEN_OVERRIDING_ROOT_KEY,
    GEN_PAN, GEN_VEL_RANGE, Generator, Preset, Zone,
)
from .parser import SoundFont


class EditSession:
    def __init__(self, sf: SoundFont):
        self.sf = sf
        self._undo: list = []
        self._redo: list = []
        self.dirty = False

    # ---------- 快照 ----------
    def _snapshot(self):
        return (copy.deepcopy(self.sf.presets),
                copy.deepcopy(self.sf.instruments),
                copy.deepcopy(self.sf.samples))

    def _restore(self, snap) -> None:
        self.sf.presets, self.sf.instruments, self.sf.samples = snap

    def _begin(self) -> None:
        self._undo.append(self._snapshot())
        if len(self._undo) > 100:
            self._undo.pop(0)
        self._redo.clear()
        self.dirty = True

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._snapshot())
        self._restore(self._undo.pop())
        self.dirty = True
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._snapshot())
        self._restore(self._redo.pop())
        self.dirty = True
        return True

    def mark_saved(self) -> None:
        self.dirty = False

    # ---------- 预设 ----------
    def find_duplicate(self, bank: int, patch: int, exclude=None):
        """返回 bank/patch 相同的已有预设（重复时提示用），没有返回 None。"""
        for p in self.sf.presets:
            if p is not exclude and p.bank == bank and p.patch == patch:
                return p
        return None

    def rename_preset(self, preset: Preset, name: str) -> None:
        self._begin()
        preset.name = name

    def set_preset_bank_patch(self, preset: Preset, bank: int, patch: int):
        """改 bank/patch。返回冲突的预设或 None（仍会执行修改，调用方负责提示）。"""
        dup = self.find_duplicate(bank, patch, exclude=preset)
        self._begin()
        preset.bank = max(0, min(65535, int(bank)))
        preset.patch = max(0, min(65535, int(patch)))
        return dup

    def copy_preset(self, preset: Preset) -> Preset:
        self._begin()
        new = copy.deepcopy(preset)
        new.name = (preset.name + " 副本")[:20]
        # 找一个空闲 patch，避免直接重复
        used = {(p.bank, p.patch) for p in self.sf.presets}
        patch = preset.patch
        while (new.bank, patch) in used and patch < 65535:
            patch += 1
        new.patch = patch
        self.sf.presets.append(new)
        return new

    def delete_preset(self, preset: Preset) -> None:
        self._begin()
        self.sf.presets = [p for p in self.sf.presets if p is not preset]

    def new_preset(self, name: str = "新预设", bank: int = 0, patch: int = 0,
                   instrument_index: int = 0) -> Preset:
        self._begin()
        zone = Zone(generators=[Generator(GEN_INSTRUMENT, instrument_index)])
        preset = Preset(name=name, bank=bank, patch=patch, zones=[zone])
        self.sf.presets.append(preset)
        return preset

    # ---------- 乐器区域 ----------
    def set_zone_key_range(self, zone: Zone, lo: int, hi: int) -> None:
        self._begin()
        zone.set_range(GEN_KEY_RANGE, lo, hi)

    def set_zone_vel_range(self, zone: Zone, lo: int, hi: int) -> None:
        self._begin()
        zone.set_range(GEN_VEL_RANGE, lo, hi)

    def set_zone_root_key(self, zone: Zone, root_key) -> None:
        """root_key 为 None 时清除根音覆盖（用采样原始音高）。"""
        self._begin()
        if root_key is None:
            zone.remove_gen(GEN_OVERRIDING_ROOT_KEY)
        else:
            zone.set_gen(GEN_OVERRIDING_ROOT_KEY, max(0, min(127, int(root_key))))

    def set_zone_fine_tune(self, zone: Zone, cents: int) -> None:
        self._begin()
        zone.set_gen(GEN_FINE_TUNE, max(-99, min(99, int(cents))))

    def set_zone_volume(self, zone: Zone, attenuation_cb: int) -> None:
        """音量以初始衰减（centibel，0=最响）表示。"""
        self._begin()
        zone.set_gen(GEN_INITIAL_ATTENUATION, max(0, min(1440, int(attenuation_cb))))

    def set_zone_pan(self, zone: Zone, pan: int) -> None:
        """声像 -500（左）.. 500（右），单位 0.1%。"""
        self._begin()
        zone.set_gen(GEN_PAN, max(-500, min(500, int(pan))))

    def set_zone_envelope(self, zone: Zone, delay=None, attack=None, hold=None,
                          decay=None, sustain=None, release=None) -> None:
        """音量包络。时间单位 timecents，延音单位 centibel 衰减。None 表示不改。"""
        from .model import (GEN_ATTACK_VOL_ENV, GEN_DECAY_VOL_ENV,
                            GEN_DELAY_VOL_ENV, GEN_HOLD_VOL_ENV,
                            GEN_RELEASE_VOL_ENV, GEN_SUSTAIN_VOL_ENV)
        self._begin()
        for oper, value in ((GEN_DELAY_VOL_ENV, delay), (GEN_ATTACK_VOL_ENV, attack),
                            (GEN_HOLD_VOL_ENV, hold), (GEN_DECAY_VOL_ENV, decay),
                            (GEN_SUSTAIN_VOL_ENV, sustain),
                            (GEN_RELEASE_VOL_ENV, release)):
            if value is not None:
                zone.set_gen(oper, int(value))

    def set_zone_generator(self, zone: Zone, oper: int, amount: int) -> None:
        self._begin()
        zone.set_gen(oper, int(amount))

    # ---------- 采样 ----------
    def rename_sample(self, index: int, name: str) -> None:
        self._begin()
        self.sf.samples[index].name = name

    def set_sample_loop(self, index: int, start_loop: int, end_loop: int) -> None:
        self._begin()
        sh = self.sf.samples[index]
        sh.start_loop = max(sh.start, min(sh.end, int(start_loop)))
        sh.end_loop = max(sh.start_loop, min(sh.end, int(end_loop)))

    def set_sample_original_pitch(self, index: int, pitch: int,
                                  correction: int = None) -> None:
        self._begin()
        sh = self.sf.samples[index]
        sh.original_pitch = max(0, min(127, int(pitch)))
        if correction is not None:
            sh.pitch_correction = max(-99, min(99, int(correction)))
