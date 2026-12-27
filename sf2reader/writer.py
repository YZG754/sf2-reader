"""SF2 回写：重建 INFO / sdta / pdta，产出可被本解析器重读的合法 SF2。
sdta 音频数据从原文件流式拷贝，不整块载入内存。
"""
from __future__ import annotations

import os
import shutil
import struct
import tempfile

from .model import Generator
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


def save_soundfont(sf: SoundFont, out_path: str, backup: bool = False) -> str:
    """把 sf 保存到 out_path。backup=True 且目标已存在时先备份为 .bak。
    先写临时文件再原子替换，避免写一半损坏原文件。返回实际写入路径。"""
    out_path = os.path.abspath(out_path)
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
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(b"RIFF" + struct.pack("<I", riff_size) + b"sfbk")
            out.write(info)
            out.write(b"LIST" + struct.pack("<I", sdta_body_size) + b"sdta")
            out.write(b"smpl" + struct.pack("<I", smpl_size))
            sf.copy_smpl_to(out)
            if appended:
                out.write(appended)
            if smpl_size & 1:
                out.write(b"\x00")
            if sf.has_sm24:
                out.write(b"sm24" + struct.pack("<I", sm24_size))
                sf.copy_sm24_to(out)
                if sm24_size > sf._sm24_size:
                    out.write(b"\x00" * (sm24_size - sf._sm24_size))
                if sm24_size & 1:
                    out.write(b"\x00")
            out.write(pdta)
        if backup and os.path.exists(out_path):
            shutil.copy2(out_path, out_path + ".bak")
        os.replace(tmp_path, out_path)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
    return out_path
