"""SF2 解析器：按 RIFF 块结构逐层读取（sfbk → INFO / sdta / pdta），
按块头长度跳转，不靠搜索字符串定位。所有整数小端序。
sdta 音频数据按需读取（mmap），不整块载入内存。
文件结构异常时读出能读的部分并记录警告，不崩溃。
"""
from __future__ import annotations

import mmap
import os
import struct
from array import array

from .model import (
    GEN_INSTRUMENT, GEN_KEY_RANGE, GEN_SAMPLE_ID, Generator, Instrument,
    Preset, SampleHeader, Zone,
)

PDTA_RECORD_SIZES = {
    b"phdr": 38, b"pbag": 4, b"pmod": 10, b"pgen": 4,
    b"inst": 22, b"ibag": 4, b"imod": 10, b"igen": 4, b"shdr": 46,
}

INFO_NAMES = {
    b"ifil": "SF2版本", b"isng": "合成引擎", b"INAM": "名称", b"ICRD": "创建日期",
    b"IENG": "作者", b"IPRD": "产品", b"ICOP": "版权", b"ICMT": "注释",
    b"ISFT": "制作软件", b"IROM": "ROM名称", b"iver": "ROM版本",
}


def decode_name(raw: bytes) -> str:
    """名称依次尝试 UTF-8、GBK、Latin-1 解码。"""
    raw = raw.split(b"\x00", 1)[0]
    for enc in ("utf-8", "gbk", "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("latin-1", "replace")


def encode_name(name: str, size: int = 20) -> bytes:
    raw = name.encode("utf-8", "replace")[: size - 1]
    # 避免截断出半个 UTF-8 字符
    while raw:
        try:
            raw.decode("utf-8")
            break
        except UnicodeDecodeError:
            raw = raw[:-1]
    return raw + b"\x00" * (size - len(raw))


class SoundFont:
    """一个已打开的 SF2。presets/instruments/samples 为可编辑模型；
    采样音频通过 mmap 按需读取。"""

    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        self.file_size = os.path.getsize(path)
        self.info: dict = {}
        self.info_chunks: list = []      # [(fourcc, raw_bytes)] 原样保留以便回写
        self.presets: list = []
        self.instruments: list = []
        self.samples: list = []
        self.warnings: list = []
        self._smpl_offset = None         # sdta/smpl 数据在文件中的偏移
        self._smpl_size = 0              # 字节数
        self._sm24_offset = None
        self._sm24_size = 0
        self._fh = None
        self._mm = None
        self._parse()

    # ---------- 基础 ----------
    def warn(self, msg: str) -> None:
        self.warnings.append(msg)

    def close(self) -> None:
        if self._mm is not None:
            self._mm.close()
            self._mm = None
        if self._fh is not None:
            self._fh.close()
            self._fh = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @property
    def smpl_samples(self) -> int:
        """smpl 块里的 16 位采样点总数。"""
        return self._smpl_size // 2

    # ---------- 解析 ----------
    def _parse(self) -> None:
        self._fh = open(self.path, "rb")
        if self.file_size == 0:
            self.warn("文件为空")
            return
        self._mm = mmap.mmap(self._fh.fileno(), 0, access=mmap.ACCESS_READ)
        mm = self._mm
        if self.file_size < 12 or mm[0:4] != b"RIFF" or mm[8:12] != b"sfbk":
            self.warn("不是 RIFF/sfbk 文件（文件头不符）")
            return
        riff_size = struct.unpack_from("<I", mm, 4)[0]
        riff_end = min(self.file_size, 8 + riff_size)
        if 8 + riff_size > self.file_size:
            self.warn(f"RIFF 声明长度 {riff_size} 超出文件实际大小，文件可能被截断")

        pdta = {}
        pos = 12
        while pos + 8 <= riff_end:
            fourcc = bytes(mm[pos:pos + 4])
            size = struct.unpack_from("<I", mm, pos + 4)[0]
            data_start = pos + 8
            data_end = data_start + size
            if data_end > self.file_size:
                self.warn(f"块 {fourcc!r} 声明长度 {size} 超出文件，截断读取")
                data_end = self.file_size
                size = max(0, data_end - data_start)
            if fourcc == b"LIST" and size >= 4:
                list_type = bytes(mm[data_start:data_start + 4])
                if list_type == b"INFO":
                    self._parse_info(data_start + 4, data_end)
                elif list_type == b"sdta":
                    self._parse_sdta(data_start + 4, data_end)
                elif list_type == b"pdta":
                    pdta = self._parse_pdta(data_start + 4, data_end)
                else:
                    self.warn(f"未知 LIST 类型 {list_type!r}，跳过")
            elif fourcc == b"LIST":
                self.warn("LIST 块过短，跳过")
            else:
                self.warn(f"顶层出现非 LIST 块 {fourcc!r}，跳过")
            pos = data_start + size + (size & 1)  # 块按偶数字节对齐

        if self._smpl_offset is None:
            self.warn("缺少 sdta/smpl 音频数据块")
        if not pdta:
            self.warn("缺少 pdta 块，无法读出预设")
            return
        self._build_model(pdta)

    def _iter_subchunks(self, start: int, end: int):
        """逐个产出 (fourcc, data_start, size)，按块头长度跳转。"""
        mm = self._mm
        pos = start
        while pos + 8 <= end:
            fourcc = bytes(mm[pos:pos + 4])
            size = struct.unpack_from("<I", mm, pos + 4)[0]
            data_start = pos + 8
            if data_start + size > end:
                self.warn(f"子块 {fourcc!r} 超出父块范围，截断读取")
                size = max(0, end - data_start)
            yield fourcc, data_start, size
            pos = data_start + size + (size & 1)
            if size == 0 and pos <= data_start:
                break

    def _parse_info(self, start: int, end: int) -> None:
        for fourcc, ds, size in self._iter_subchunks(start, end):
            raw = bytes(self._mm[ds:ds + size])
            self.info_chunks.append((fourcc, raw))
            if fourcc in (b"ifil", b"iver") and size >= 4:
                major, minor = struct.unpack_from("<HH", raw, 0)
                self.info[fourcc.decode()] = f"{major}.{minor:02d}"
            else:
                self.info[fourcc.decode("latin-1")] = decode_name(raw)

    def _parse_sdta(self, start: int, end: int) -> None:
        for fourcc, ds, size in self._iter_subchunks(start, end):
            if fourcc == b"smpl":
                self._smpl_offset, self._smpl_size = ds, size
            elif fourcc == b"sm24":
                self._sm24_offset, self._sm24_size = ds, size
            else:
                self.warn(f"sdta 中未知子块 {fourcc!r}，跳过")

    def _parse_pdta(self, start: int, end: int) -> dict:
        pdta = {}
        for fourcc, ds, size in self._iter_subchunks(start, end):
            rec = PDTA_RECORD_SIZES.get(fourcc)
            if rec is None:
                self.warn(f"pdta 中未知子块 {fourcc!r}，跳过")
                continue
            if size % rec != 0:
                self.warn(f"{fourcc.decode()} 大小 {size} 不是记录长度 {rec} 的整数倍，尾部忽略")
            count = size // rec
            pdta[fourcc] = (ds, count)
        for need in PDTA_RECORD_SIZES:
            if need not in pdta:
                self.warn(f"pdta 缺少 {need.decode()} 子块")
        return pdta

    # ---------- 模型构建 ----------
    def _records(self, pdta: dict, fourcc: bytes, fmt: str) -> list:
        if fourcc not in pdta:
            return []
        ds, count = pdta[fourcc]
        rec = PDTA_RECORD_SIZES[fourcc]
        out = []
        for i in range(count):
            try:
                out.append(struct.unpack_from(fmt, self._mm, ds + i * rec))
            except struct.error:
                self.warn(f"{fourcc.decode()} 第 {i} 条记录读取失败")
                break
        return out

    def _build_zones(self, bags, gens, mods, bag_start, bag_end, label):
        """bags: [(genNdx, modNdx)]；返回 Zone 列表。"""
        zones = []
        for bi in range(bag_start, min(bag_end, len(bags))):
            gen_ndx, mod_ndx = bags[bi]
            gen_end = bags[bi + 1][0] if bi + 1 < len(bags) else len(gens)
            mod_end = bags[bi + 1][1] if bi + 1 < len(bags) else len(mods)
            if gen_ndx > len(gens) or gen_end > len(gens) or gen_end < gen_ndx:
                self.warn(f"{label} 区域 {bi} 的生成器索引异常 ({gen_ndx}..{gen_end})，已钳制")
                gen_ndx = min(gen_ndx, len(gens))
                gen_end = max(gen_ndx, min(gen_end, len(gens)))
            zone = Zone(
                generators=[Generator(op, amt) for op, amt in gens[gen_ndx:gen_end]],
                modulators=list(mods[mod_ndx:mod_end]) if 0 <= mod_ndx <= mod_end <= len(mods) else [],
            )
            zones.append(zone)
        return zones

    def _build_model(self, pdta: dict) -> None:
        phdr = self._records(pdta, b"phdr", "<20sHHHIII")
        pbag = self._records(pdta, b"pbag", "<HH")
        pgen = self._records(pdta, b"pgen", "<Hh")
        inst = self._records(pdta, b"inst", "<20sH")
        ibag = self._records(pdta, b"ibag", "<HH")
        igen = self._records(pdta, b"igen", "<Hh")
        shdr = self._records(pdta, b"shdr", "<20sIIIIIBbHH")

        def raw_mods(fourcc):
            if fourcc not in pdta:
                return []
            ds, count = pdta[fourcc]
            return [bytes(self._mm[ds + i * 10: ds + i * 10 + 10]) for i in range(count)]

        pmod, imod = raw_mods(b"pmod"), raw_mods(b"imod")

        # 采样（最后一条 EOS 结束标记不计入）
        for i, r in enumerate(shdr):
            name = decode_name(r[0])
            if i == len(shdr) - 1 and name == "EOS":
                break
            self.samples.append(SampleHeader(
                name=name, start=r[1], end=r[2], start_loop=r[3], end_loop=r[4],
                sample_rate=r[5], original_pitch=r[6], pitch_correction=r[7],
                sample_link=r[8], sample_type=r[9]))
        else:
            if shdr:
                self.warn("shdr 缺少 EOS 结束标记")

        # 乐器（最后一条 EOI 不计入）
        inst_bags = []
        for i, r in enumerate(inst):
            name = decode_name(r[0])
            if i == len(inst) - 1 and name == "EOI":
                inst_bags.append(r[1])
                break
            inst_bags.append(r[1])
            self.instruments.append(Instrument(name=name))
        else:
            if inst:
                self.warn("inst 缺少 EOI 结束标记")
                inst_bags.append(len(ibag))
        for i, instrument in enumerate(self.instruments):
            instrument.zones = self._build_zones(
                ibag, igen, imod, inst_bags[i], inst_bags[i + 1], f"乐器「{instrument.name}」")

        # 预设（最后一条 EOP 不计入）
        preset_bags = []
        for i, r in enumerate(phdr):
            name = decode_name(r[0])
            if i == len(phdr) - 1 and name == "EOP":
                preset_bags.append(r[3])
                break
            preset_bags.append(r[3])
            self.presets.append(Preset(
                name=name, patch=r[1], bank=r[2],
                library=r[4], genre=r[5], morphology=r[6]))
        else:
            if phdr:
                self.warn("phdr 缺少 EOP 结束标记")
                preset_bags.append(len(pbag))
        for i, preset in enumerate(self.presets):
            preset.zones = self._build_zones(
                pbag, pgen, pmod, preset_bags[i], preset_bags[i + 1], f"预设「{preset.name}」")

        # 引用完整性检查（只警告）
        for p in self.presets:
            for idx in p.instrument_indices():
                if not (0 <= idx < len(self.instruments)):
                    self.warn(f"预设「{p.name}」引用了不存在的乐器 #{idx}")
        for ins in self.instruments:
            for idx in ins.sample_indices():
                if not (0 <= idx < len(self.samples)):
                    self.warn(f"乐器「{ins.name}」引用了不存在的采样 #{idx}")

    # ---------- 键位范围 ----------
    def preset_key_range(self, preset: Preset) -> tuple:
        """预设实际覆盖的键位范围：预设区域 43 号与乐器区域 43 号取交集后并集。
        没写 43 号参数按 0–127。无有效区域时返回 (0, 127)。"""
        lo_all, hi_all = 128, -1
        for zone in preset.zones:
            g = zone.gen(GEN_INSTRUMENT)
            if g is None:
                continue
            p_lo, p_hi = zone.key_range
            if not (0 <= g.amount < len(self.instruments)):
                continue
            for iz in self.instruments[g.amount].zones:
                if iz.gen(GEN_SAMPLE_ID) is None:
                    continue
                i_lo, i_hi = iz.key_range
                lo, hi = max(p_lo, i_lo), min(p_hi, i_hi)
                if lo <= hi:
                    lo_all, hi_all = min(lo_all, lo), max(hi_all, hi)
        if hi_all < 0:
            return (0, 127)
        return (lo_all, hi_all)

    def preset_instrument_names(self, preset: Preset) -> list:
        names = []
        for idx in preset.instrument_indices():
            if 0 <= idx < len(self.instruments):
                names.append(self.instruments[idx].name)
        return names

    def sorted_presets(self) -> list:
        return sorted(self.presets, key=lambda p: (p.bank, p.patch))

    # ---------- 采样数据（按需读取） ----------
    def read_sample(self, index: int) -> array:
        """读取第 index 个采样的 16 位 PCM（array('h')）。ROM 采样返回空。"""
        if not (0 <= index < len(self.samples)):
            raise IndexError(f"采样索引越界: {index}")
        sh = self.samples[index]
        if sh.is_rom or self._smpl_offset is None or sh.length == 0:
            return array("h")
        start = max(0, sh.start)
        end = min(sh.end, self.smpl_samples)
        if end <= start:
            self.warn(f"采样「{sh.name}」范围 {sh.start}..{sh.end} 超出 smpl 数据")
            return array("h")
        raw = self._mm[self._smpl_offset + start * 2: self._smpl_offset + end * 2]
        data = array("h")
        data.frombytes(bytes(raw))
        return data

    def copy_smpl_to(self, out_fh) -> None:
        """把 smpl 原始数据流式拷贝到文件对象（回写时用，不整块载入）。"""
        if self._smpl_offset is None:
            return
        pos, remaining = self._smpl_offset, self._smpl_size
        while remaining > 0:
            chunk = min(remaining, 1 << 20)
            out_fh.write(self._mm[pos:pos + chunk])
            pos += chunk
            remaining -= chunk

    def copy_sm24_to(self, out_fh) -> bool:
        if self._sm24_offset is None:
            return False
        pos, remaining = self._sm24_offset, self._sm24_size
        while remaining > 0:
            chunk = min(remaining, 1 << 20)
            out_fh.write(self._mm[pos:pos + chunk])
            pos += chunk
            remaining -= chunk
        return True

    @property
    def has_sm24(self) -> bool:
        return self._sm24_offset is not None


def open_soundfont(path: str) -> SoundFont:
    return SoundFont(path)
