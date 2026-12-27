"""编辑模型：预设/乐器区域/采样的修改操作 + 撤销/重做。
每次操作前深拷贝快照，撤销即恢复快照（模型不大，几百 MB 文件的 pdta 也只有 MB 级）。"""
from __future__ import annotations

from contextlib import contextmanager

from .i18n import tr
from .model import (
    GEN_COARSE_TUNE, GEN_FINE_TUNE, GEN_INITIAL_ATTENUATION,
    GEN_INSTRUMENT, GEN_KEY_RANGE,
    GEN_OVERRIDING_ROOT_KEY, GEN_PAN, GEN_SAMPLE_ID, GEN_SAMPLE_MODES,
    GEN_VEL_RANGE, Generator, Instrument, Preset, SampleHeader, Zone, _uid,
)
from .parser import SoundFont


class EditSession:
    def __init__(self, sf: SoundFont):
        self.sf = sf
        self._undo: list = []
        self._grouped = 0
        self._redo: list = []
        self._rev = 0          # 当前状态编号
        self._next_rev = 0
        self._saved_rev = 0    # 磁盘上的状态编号
        self._original = self._snapshot()

    @property
    def dirty(self) -> bool:
        return self._rev != self._saved_rev

    @property
    def revision(self) -> int:
        return self._rev

    # ---------- 快照 ----------
    def _snapshot(self):
        # 手工 clone 比 copy.deepcopy 快一个数量级（大库打开/每步编辑都要拍）
        from array import array as _array
        return ([p.clone() for p in self.sf.presets],
                [i.clone() for i in self.sf.instruments],
                [s.clone() for s in self.sf.samples],
                {k: _array("h", v)
                 for k, v in self.sf.new_sample_data.items()})

    def _restore(self, snap) -> None:
        (self.sf.presets, self.sf.instruments, self.sf.samples,
         self.sf.new_sample_data) = snap

    def original_snapshot(self):
        """打开文件时的原始状态（A/B 对比的 A 侧）。"""
        return self._original

    def set_original(self) -> None:
        self._original = self._snapshot()

    def _begin(self, label: str = None) -> None:
        if self._grouped:
            return
        self._undo.append((label or tr("hist_edit"), self._snapshot(), self._rev))
        if len(self._undo) > 100:
            self._undo.pop(0)
        self._redo.clear()
        self._next_rev += 1
        self._rev = self._next_rev

    @contextmanager
    def group(self, label: str):
        """把一组修改合成一步撤销。"""
        self._begin(label)
        self._grouped += 1
        try:
            yield
        finally:
            self._grouped -= 1

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        label, snap, rev = self._undo.pop()
        self._redo.append((label, self._snapshot(), self._rev))
        self._restore(snap)
        self._rev = rev
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        label, snap, rev = self._redo.pop()
        self._undo.append((label, self._snapshot(), self._rev))
        self._restore(snap)
        self._rev = rev
        return True

    def history(self):
        """撤销历史：返回 (labels, current_index)。labels[0] 是初始状态。"""
        labels = [tr("hist_initial")]
        labels += [entry[0] for entry in self._undo]
        labels += [entry[0] for entry in reversed(self._redo)]
        return labels, len(self._undo)

    def jump_to(self, index: int) -> bool:
        """跳到历史中的某个状态（0=初始）。"""
        labels, current = self.history()
        index = max(0, min(len(labels) - 1, int(index)))
        moved = False
        while current > index and self.undo():
            current -= 1
            moved = True
        while current < index and self.redo():
            current += 1
            moved = True
        return moved

    def mark_saved(self) -> None:
        self._saved_rev = self._rev

    def mark_unsaved(self) -> None:
        """新建空白库：尚未落盘，任何状态（含撤销回初始）都算未保存。"""
        self._saved_rev = -1

    def free_slot(self, bank: int, patch: int = 0, used=None):
        """从 (bank, patch) 起找一个空位（patch 限 MIDI 的 0–127）。"""
        if used is None:
            used = {(p.bank, p.patch) for p in self.sf.presets}
        for b in range(bank, 16384):
            for q in [*range(patch, 128), *range(0, patch)]:
                if (b, q) not in used:
                    return b, q
        return bank, patch

    # ---------- 预设 ----------
    def find_duplicate(self, bank: int, patch: int, exclude=None):
        """返回 bank/patch 相同的已有预设（重复时提示用），没有返回 None。"""
        for p in self.sf.presets:
            if p is not exclude and p.bank == bank and p.patch == patch:
                return p
        return None

    def rename_preset(self, preset: Preset, name: str) -> None:
        self._begin(tr("hist_rename_preset", name=name))
        preset.name = name

    def set_preset_bank_patch(self, preset: Preset, bank: int, patch: int):
        """改 bank/patch。返回冲突的预设或 None（仍会执行修改，调用方负责提示）。"""
        dup = self.find_duplicate(bank, patch, exclude=preset)
        self._begin(tr("hist_bank_patch", name=preset.name))
        preset.bank = max(0, min(65535, int(bank)))
        preset.patch = max(0, min(65535, int(patch)))
        return dup

    def copy_preset(self, preset: Preset) -> Preset:
        self._begin(tr("hist_copy_preset", name=preset.name))
        new = preset.clone()
        new.uid = next(_uid)
        new.name = (preset.name + tr("copy_suffix"))[:20]
        # 找一个空闲位置，避免直接重复
        new.bank, new.patch = self.free_slot(preset.bank, preset.patch)
        self.sf.presets.append(new)
        return new

    def delete_preset(self, preset: Preset) -> None:
        self._begin(tr("hist_delete_preset", name=preset.name))
        self.sf.presets = [p for p in self.sf.presets if p is not preset]

    def new_preset(self, name: str = None, bank: int = 0, patch: int = 0,
                   instrument_index: int = 0) -> Preset:
        if name is None:
            name = tr("new_preset_name")
        self._begin(tr("hist_new_preset", name=name))
        zone = Zone(generators=[Generator(GEN_INSTRUMENT, instrument_index)])
        bank, patch = self.free_slot(bank, patch)
        preset = Preset(name=name, bank=bank, patch=patch, zones=[zone])
        self.sf.presets.append(preset)
        return preset

    # ---------- 乐器区域 ----------
    def set_zone_key_range(self, zone: Zone, lo: int, hi: int) -> None:
        self._begin(tr("hist_zone_key"))
        zone.set_range(GEN_KEY_RANGE, lo, hi)

    def set_zone_vel_range(self, zone: Zone, lo: int, hi: int) -> None:
        self._begin(tr("hist_zone_vel"))
        zone.set_range(GEN_VEL_RANGE, lo, hi)

    def set_zone_root_key(self, zone: Zone, root_key) -> None:
        """root_key 为 None 时清除根音覆盖（用采样原始音高）。"""
        self._begin(tr("hist_zone_root"))
        if root_key is None:
            zone.remove_gen(GEN_OVERRIDING_ROOT_KEY)
        else:
            zone.set_gen(GEN_OVERRIDING_ROOT_KEY, max(0, min(127, int(root_key))))

    def set_zone_fine_tune(self, zone: Zone, cents: int) -> None:
        self._begin(tr("hist_zone_fine"))
        zone.set_gen(GEN_FINE_TUNE, max(-99, min(99, int(cents))))

    def set_zone_coarse_tune(self, zone: Zone, semitones: int) -> None:
        self._begin(tr("hist_zone_coarse"))
        zone.set_gen(GEN_COARSE_TUNE, max(-120, min(120, int(semitones))))

    def set_zone_volume(self, zone: Zone, attenuation_cb: int) -> None:
        """音量以初始衰减（centibel，0=最响）表示。"""
        self._begin(tr("hist_zone_volume"))
        zone.set_gen(GEN_INITIAL_ATTENUATION, max(0, min(1440, int(attenuation_cb))))

    def set_zone_pan(self, zone: Zone, pan: int) -> None:
        """声像 -500（左）.. 500（右），单位 0.1%。"""
        self._begin(tr("hist_zone_pan"))
        zone.set_gen(GEN_PAN, max(-500, min(500, int(pan))))

    def set_zone_envelope(self, zone: Zone, delay=None, attack=None, hold=None,
                          decay=None, sustain=None, release=None) -> None:
        """音量包络。时间单位 timecents，延音单位 centibel 衰减。None 表示不改。"""
        from .model import (GEN_ATTACK_VOL_ENV, GEN_DECAY_VOL_ENV,
                            GEN_DELAY_VOL_ENV, GEN_HOLD_VOL_ENV,
                            GEN_RELEASE_VOL_ENV, GEN_SUSTAIN_VOL_ENV)
        self._begin(tr("hist_zone_envelope"))
        for oper, value in ((GEN_DELAY_VOL_ENV, delay), (GEN_ATTACK_VOL_ENV, attack),
                            (GEN_HOLD_VOL_ENV, hold), (GEN_DECAY_VOL_ENV, decay),
                            (GEN_SUSTAIN_VOL_ENV, sustain),
                            (GEN_RELEASE_VOL_ENV, release)):
            if value is not None:
                zone.set_gen(oper, int(value))

    def set_zone_generator(self, zone: Zone, oper: int, amount: int) -> None:
        self._begin(tr("hist_zone_gen"))
        zone.set_gen(oper, int(amount))


    # ---------- 批量编辑区域 ----------
    def batch_edit_zones(self, zones, changes: dict) -> int:
        """批量修改多个乐器区域，一步撤销。
        changes: {字段: (模式, 值)}，模式 "delta"=相对 / "abs"=设为该值。
        字段 attenuation/pan/fine_tune/coarse_tune 支持两种模式；
        key_lo/key_hi/vel_lo/vel_hi 仅 delta 平移端点；
        root_key 仅 abs（-1 清除覆盖）。返回修改的区域数。"""
        zones = list(zones)
        if not zones or not changes:
            return 0
        self._begin(tr("hist_batch_zones", n=len(zones)))
        scalar = {
            "attenuation": (GEN_INITIAL_ATTENUATION, 0, 1440),
            "pan": (GEN_PAN, -500, 500),
            "fine_tune": (GEN_FINE_TUNE, -99, 99),
            "coarse_tune": (GEN_COARSE_TUNE, -120, 120),
        }
        for zone in zones:
            for field, (mode, value) in changes.items():
                value = int(value)
                if field in scalar:
                    oper, lo, hi = scalar[field]
                    cur = zone.gen_amount(oper, 0)
                    new = cur + value if mode == "delta" else value
                    zone.set_gen(oper, max(lo, min(hi, new)))
                elif field in ("key_lo", "key_hi", "vel_lo", "vel_hi"):
                    oper = GEN_KEY_RANGE if field.startswith("key") else GEN_VEL_RANGE
                    rlo, rhi = (zone.key_range if oper == GEN_KEY_RANGE
                                else zone.vel_range)
                    if field.endswith("_lo"):
                        rlo = max(0, min(127, rlo + value))
                    else:
                        rhi = max(0, min(127, rhi + value))
                    zone.set_range(oper, rlo, rhi)
                elif field == "root_key":
                    if value < 0:
                        zone.remove_gen(GEN_OVERRIDING_ROOT_KEY)
                    else:
                        zone.set_gen(GEN_OVERRIDING_ROOT_KEY,
                                     max(0, min(127, value)))
        return len(zones)

    # ---------- WAV 导入 ----------
    def add_sample(self, name, data, sample_rate, root_key=60, loop=None,
                   sample_type=1, sample_link=0) -> int:
        """追加一个新采样（数据存内存，保存时写入 smpl 尾部）。返回索引。
        调用方应在同一批导入前先 _begin() 一次（import_wav_preset 已处理）。"""
        sf = self.sf
        start = sf.smpl_samples + 46
        for index, existing in sf.new_sample_data.items():
            if index < len(sf.samples):
                start = max(start, sf.samples[index].end + 46)
        end = start + len(data)
        loop_start, loop_end = start, start
        if loop and loop[1] > loop[0]:
            loop_start = start + max(0, min(len(data), loop[0]))
            loop_end = start + max(0, min(len(data), loop[1]))
        header = SampleHeader(
            name=name[:20], start=start, end=end,
            start_loop=loop_start, end_loop=loop_end,
            sample_rate=int(sample_rate),
            original_pitch=max(0, min(127, int(root_key))),
            pitch_correction=0, sample_link=sample_link,
            sample_type=sample_type)
        sf.samples.append(header)
        index = len(sf.samples) - 1
        from array import array as _array
        sf.new_sample_data[index] = _array("h", data)
        return index

    def import_wav_preset(self, wav: dict, name: str = None, bank: int = 0,
                          key_lo: int = 0, key_hi: int = 127,
                          root_key: int = None, use_loop: bool = True):
        """由 parse_wav() 结果新建乐器+预设。双声道拆左右采样+声像区域。
        返回新建的 Preset。bank 内 patch 自动找空位。"""
        self._begin(tr("hist_import_wav"))
        sf = self.sf
        name = (name or wav.get("name") or tr("new_preset_name"))[:20]
        root = root_key if root_key is not None else (
            wav.get("root_key") if wav.get("root_key") is not None else 60)
        loop = wav.get("loop") if use_loop else None
        channels = wav["channels"]
        zones = []
        if len(channels) >= 2:
            left = self.add_sample(name + " L", channels[0],
                                   wav["sample_rate"], root, loop,
                                   sample_type=4)
            right = self.add_sample(name + " R", channels[1],
                                    wav["sample_rate"], root, loop,
                                    sample_type=2, sample_link=left)
            sf.samples[left].sample_link = right
            for index, pan in ((left, -500), (right, 500)):
                gens = [Generator.make_range(GEN_KEY_RANGE, key_lo, key_hi),
                        Generator(GEN_PAN, pan)]
                if loop:
                    gens.append(Generator(GEN_SAMPLE_MODES, 1))
                gens.append(Generator(GEN_SAMPLE_ID, index))
                zones.append(Zone(generators=gens))
        else:
            index = self.add_sample(name, channels[0], wav["sample_rate"],
                                    root, loop, sample_type=1)
            gens = [Generator.make_range(GEN_KEY_RANGE, key_lo, key_hi)]
            if loop:
                gens.append(Generator(GEN_SAMPLE_MODES, 1))
            gens.append(Generator(GEN_SAMPLE_ID, index))
            zones.append(Zone(generators=gens))
        instrument = Instrument(name=name, zones=zones)
        sf.instruments.append(instrument)
        bank, patch = self.free_slot(bank)
        preset = Preset(name=name, bank=bank, patch=patch, zones=[
            Zone(generators=[Generator(GEN_INSTRUMENT,
                                       len(sf.instruments) - 1)])])
        sf.presets.append(preset)
        return preset

    # ---------- 采样 ----------
    def rename_sample(self, index: int, name: str) -> None:
        self._begin(tr("hist_rename_sample", name=name))
        self.sf.samples[index].name = name

    def set_sample_loop(self, index: int, start_loop: int, end_loop: int) -> None:
        self._begin(tr("hist_sample_loop"))
        sh = self.sf.samples[index]
        sh.start_loop = max(sh.start, min(sh.end, int(start_loop)))
        sh.end_loop = max(sh.start_loop, min(sh.end, int(end_loop)))

    def set_sample_original_pitch(self, index: int, pitch: int,
                                  correction: int = None) -> None:
        self._begin(tr("hist_sample_pitch"))
        sh = self.sf.samples[index]
        sh.original_pitch = max(0, min(127, int(pitch)))
        if correction is not None:
            sh.pitch_correction = max(-99, min(99, int(correction)))
