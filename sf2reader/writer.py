"""SF2 回写：重建 INFO / sdta / pdta，产出可被本解析器重读的合法 SF2。
sdta 音频数据从原文件流式拷贝，不整块载入内存。
"""
from __future__ import annotations

import glob
import os
import shutil
import struct
import tempfile
from datetime import datetime

BACKUP_KEEP = 5     # 时间戳备份保留份数（另加永不覆盖的原始 .bak）

from .parser import SoundFont, encode_name


def _chunk(fourcc: bytes, data: bytes) -> bytes:
    pad = b"\x00" if len(data) & 1 else b""
    return fourcc + struct.pack("<I", len(data)) + data + pad


def _list_chunk(list_type: bytes, body: bytes) -> bytes:
    return _chunk(b"LIST", list_type + body)


def _build_pdta(sf: SoundFont) -> bytes:
    # phdr / pbag / pgen / pmod
    phdr, pbag, pgen, pmod = [], [], [], []
    for preset in sf.presets:
        phdr.append(struct.pack(
            "<20sHHHIII", encode_name(preset.name), preset.patch & 0xFFFF,
            preset.bank & 0xFFFF, len(pbag), preset.library, preset.genre,
            preset.morphology))
        for zone in preset.zones:
            pbag.append(struct.pack("<HH", len(pgen), len(pmod)))
            for g in zone.generators:
                pgen.append(struct.pack("<Hh", g.oper, _clamp_i16(g.amount)))
            pmod.extend(zone.modulators)
    phdr.append(struct.pack("<20sHHHIII", encode_name("EOP"), 0, 0, len(pbag), 0, 0, 0))
    pbag.append(struct.pack("<HH", len(pgen), len(pmod)))
    pgen.append(struct.pack("<Hh", 0, 0))
    pmod.append(b"\x00" * 10)

    # inst / ibag / igen / imod
    inst, ibag, igen, imod = [], [], [], []
    for instrument in sf.instruments:
        inst.append(struct.pack("<20sH", encode_name(instrument.name), len(ibag)))
        for zone in instrument.zones:
            ibag.append(struct.pack("<HH", len(igen), len(imod)))
            for g in zone.generators:
                igen.append(struct.pack("<Hh", g.oper, _clamp_i16(g.amount)))
            imod.extend(zone.modulators)
    inst.append(struct.pack("<20sH", encode_name("EOI"), len(ibag)))
    ibag.append(struct.pack("<HH", len(igen), len(imod)))
    igen.append(struct.pack("<Hh", 0, 0))
    imod.append(b"\x00" * 10)

    # shdr
    shdr = []
    for sh in sf.samples:
        shdr.append(struct.pack(
            "<20sIIIIIBbHH", encode_name(sh.name), sh.start, sh.end,
            sh.start_loop, sh.end_loop, sh.sample_rate,
            max(0, min(255, sh.original_pitch)),
            max(-128, min(127, sh.pitch_correction)),
            sh.sample_link, sh.sample_type))
    shdr.append(struct.pack("<20sIIIIIBbHH", encode_name("EOS"),
                            0, 0, 0, 0, 0, 0, 0, 0, 0))

    body = b"".join([
        _chunk(b"phdr", b"".join(phdr)),
        _chunk(b"pbag", b"".join(pbag)),
        _chunk(b"pmod", b"".join(pmod)),
        _chunk(b"pgen", b"".join(pgen)),
        _chunk(b"inst", b"".join(inst)),
        _chunk(b"ibag", b"".join(ibag)),
        _chunk(b"imod", b"".join(imod)),
        _chunk(b"igen", b"".join(igen)),
        _chunk(b"shdr", b"".join(shdr)),
    ])
    return _list_chunk(b"pdta", body)


def _clamp_i16(v: int) -> int:
    v = int(v)
    if v > 32767:  # 范围型 amount 的 lo/hi 拼出的无符号值
        v -= 65536
    return max(-32768, min(32767, v))


def _build_info(sf: SoundFont) -> bytes:
    chunks = sf.info_chunks or [(b"ifil", struct.pack("<HH", 2, 1))]
    body = b"".join(_chunk(fourcc, raw) for fourcc, raw in chunks)
    return _list_chunk(b"INFO", body)


def make_backup(path: str, keep: int = BACKUP_KEEP, now=None):
    """覆盖保存前的备份：
    - 第一次：原文件存为 path + ".bak"，之后永不覆盖（最初的原件可找回）。
    - 之后每次：path + ".bak-YYYYMMDD-HHMMSS" 时间戳备份，
      只保留最近 keep 份，旧的自动删。
    返回新建的备份路径；目标不存在时返回 None。"""
    if not os.path.exists(path):
        return None
    original = path + ".bak"
    if not os.path.exists(original):
        shutil.copy2(path, original)
        _prune_backups(path, keep)
        return original
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    candidate = f"{path}.bak-{stamp}"
    n = 2
    while os.path.exists(candidate):      # 同一秒内多次保存
        candidate = f"{path}.bak-{stamp}-{n}"
        n += 1
    shutil.copy2(path, candidate)
    _prune_backups(path, keep)
    return candidate


def _prune_backups(path: str, keep: int) -> None:
    stamped = sorted(glob.glob(glob.escape(path) + ".bak-*"))
    for old in stamped[:-keep] if keep > 0 else stamped:
        try:
            os.unlink(old)
        except OSError:
            pass


def save_soundfont(sf: SoundFont, out_path: str, backup: bool = False,
                   adopt: bool = False, progress=None, cancel=None) -> str:
    """把 sf 保存到 out_path。backup=True 且目标已存在时先备份
    （首次 .bak 永不覆盖，之后时间戳备份保留最近 5 份）。
    先写临时文件再原子替换，避免写一半损坏原文件。返回实际写入路径。
    progress(fraction 0..1) 按已写字节报告；cancel() 为 True 时在
    替换原文件之前中止并抛 InterruptedError，原文件保持不变。"""
    out_path = os.path.abspath(out_path)
    same = bool(sf.path) and os.path.exists(out_path) and os.path.samefile(out_path, sf.path)
    info = _build_info(sf)
    pdta = _build_pdta(sf)
    appended = sf.appended_smpl_bytes()
    smpl_size = sf._smpl_size + len(appended)
    sm24_size = sf._sm24_size if sf.has_sm24 else 0
    if sf.has_sm24 and appended:
        # sm24 与 smpl 等长（每采样点 1 字节低位），新采样补零
        sm24_size = max(sm24_size, smpl_size // 2)
    # sdta: LIST + 'sdta' + smpl 块头 + 数据(+填充) [+ sm24]
    sdta_body_size = 4 + 8 + smpl_size + (smpl_size & 1)
    if sf.has_sm24:
        sdta_body_size += 8 + sm24_size + (sm24_size & 1)
    riff_size = 4 + len(info) + (8 + sdta_body_size) + len(pdta)

    directory = os.path.dirname(out_path) or "."
    fd, tmp_path = tempfile.mkstemp(prefix=".sf2reader-", suffix=".tmp", dir=directory)
    total_bytes = 8 + riff_size

    def report(done):
        if progress is not None:
            progress(max(0.0, min(1.0, done / max(1, total_bytes))))

    try:
        with os.fdopen(fd, "wb") as out:
            out.write(b"RIFF" + struct.pack("<I", riff_size) + b"sfbk")
            out.write(info)
            out.write(b"LIST" + struct.pack("<I", sdta_body_size) + b"sdta")
            out.write(b"smpl" + struct.pack("<I", smpl_size))
            base = out.tell()
            sf.copy_smpl_to(
                out,
                progress=lambda done, _t: report(base + done),
                cancel=cancel)
            if cancel is not None and cancel():
                raise InterruptedError("cancelled")
            if appended:
                out.write(appended)
                report(out.tell())
            if smpl_size & 1:
                out.write(b"\x00")
            if sf.has_sm24:
                out.write(b"sm24" + struct.pack("<I", sm24_size))
                sf.copy_sm24_to(out, cancel=cancel)
                if sm24_size > sf._sm24_size:
                    out.write(b"\x00" * (sm24_size - sf._sm24_size))
                if sm24_size & 1:
                    out.write(b"\x00")
            out.write(pdta)
            report(total_bytes)
        if cancel is not None and cancel():
            raise InterruptedError("cancelled")
        if backup:
            make_backup(out_path)
        if same:
            # Windows 不允许替换仍被映射/打开的文件：先放开，换完再打开
            source = sf.path
            sf.close()
            try:
                os.replace(tmp_path, out_path)
            finally:
                sf.reopen(source)
        else:
            os.replace(tmp_path, out_path)
            if adopt:
                sf.reopen(out_path)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
    return out_path
