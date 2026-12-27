"""WAV 读写：采样导出（带 smpl 循环块）与 WAV 导入解析。

导入支持 PCM 8/16/24/32 位与 IEEE float 32/64 位，单/双声道
（双声道拆左右两个采样）。导出写 fmt/data/smpl/LIST-INFO，
循环点与原始音高（smpl 的 MIDI unity note）随文件保存。
"""
from __future__ import annotations

import os
import re
import struct
from array import array

from .i18n import tr

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def note_name(key: int) -> str:
    return f"{NOTE_NAMES[key % 12]}{key // 12 - 1}"


def parse_wav(path: str) -> dict:
    """解析 WAV，返回 {channels: [array('h'), ...], sample_rate, loop,
    root_key, name}。loop 为 (start, end) 采样点或 None；
    root_key 为 smpl unity note 或 None。"""
    with open(path, "rb") as fh:
        blob = fh.read()
    if len(blob) < 44 or blob[0:4] != b"RIFF" or blob[8:12] != b"WAVE":
        raise ValueError(tr("wav_not_riff"))
    fmt = None
    data = None
    loop = None
    root_key = None
    name = ""
    pos = 12
    while pos + 8 <= len(blob):
        fourcc = blob[pos:pos + 4]
        size = struct.unpack_from("<I", blob, pos + 4)[0]
        body = blob[pos + 8:pos + 8 + size]
        if fourcc == b"fmt " and len(body) >= 16:
            fmt = struct.unpack_from("<HHIIHH", body, 0)
            # WAVE_FORMAT_EXTENSIBLE（多数 24/32 位 WAV）：真实格式在子类型里
            if fmt[0] == 0xFFFE and len(body) >= 26:
                fmt = (struct.unpack_from("<H", body, 24)[0],) + fmt[1:]
        elif fourcc == b"data":
            data = body
        elif fourcc == b"smpl" and len(body) >= 36:
            root_key = struct.unpack_from("<I", body, 12)[0]
            num_loops = struct.unpack_from("<I", body, 28)[0]
            if num_loops >= 1 and len(body) >= 60:
                _id, _type, start, end = struct.unpack_from("<IIII", body, 36)
                if end > start:
                    loop = (start, end + 1)  # WAV end 含尾点，SF2 为开区间
            if root_key is not None and root_key > 127:
                root_key = None
        elif fourcc == b"LIST" and len(body) >= 4 and body[:4] == b"INFO":
            sub = 4
            while sub + 8 <= len(body):
                sub_id = body[sub:sub + 4]
                sub_size = struct.unpack_from("<I", body, sub + 4)[0]
                if sub_id == b"INAM":
                    raw = body[sub + 8:sub + 8 + sub_size].split(b"\x00")[0]
                    for enc in ("utf-8", "gbk", "latin-1"):
                        try:
                            name = raw.decode(enc)
                            break
                        except UnicodeDecodeError:
                            continue
                sub += 8 + sub_size + (sub_size & 1)
        pos += 8 + size + (size & 1)
    if fmt is None or data is None:
        raise ValueError(tr("wav_no_data"))
    audio_format, channels, sample_rate, _br, _ba, bits = fmt
    channels = max(1, channels)
    samples = _decode_pcm(data, audio_format, bits)
    if channels >= 2:    # 多声道只取前两路
        left = samples[0::channels]
        right = samples[1::channels]
        n = min(len(left), len(right))
        channel_data = [left[:n], right[:n]]
    else:
        channel_data = [samples]
    return {"channels": channel_data, "sample_rate": sample_rate,
            "loop": loop, "root_key": root_key,
            "name": name or os.path.splitext(os.path.basename(path))[0]}


def _decode_pcm(data: bytes, audio_format: int, bits: int) -> array:
    out = array("h")
    if audio_format == 1:  # PCM
        if bits == 16:
            n = len(data) // 2
            out.frombytes(data[:n * 2])
            if struct.pack("=h", 1) != struct.pack("<h", 1):
                out.byteswap()
            return out
        if bits == 8:  # 无符号 8 位
            return array("h", [(b - 128) << 8 for b in data])
        if bits == 24:
            vals = []
            for i in range(0, len(data) - 2, 3):
                v = data[i] | (data[i + 1] << 8) | (data[i + 2] << 16)
                if v & 0x800000:
                    v -= 0x1000000
                vals.append(v >> 8)
            return array("h", vals)
        if bits == 32:
            n = len(data) // 4
            raw = array("i")
            raw.frombytes(data[:n * 4])
            if struct.pack("=i", 1) != struct.pack("<i", 1):
                raw.byteswap()
            return array("h", [v >> 16 for v in raw])
    if audio_format == 3:  # IEEE float
        if bits == 32:
            n = len(data) // 4
            raw = array("f")
            raw.frombytes(data[:n * 4])
        elif bits == 64:
            n = len(data) // 8
            raw = array("d")
            raw.frombytes(data[:n * 8])
        else:
            raise ValueError(tr("wav_unsupported", fmt=audio_format, bits=bits))
        return array("h", [max(-32768, min(32767, int(v * 32767))) for v in raw])
    raise ValueError(tr("wav_unsupported", fmt=audio_format, bits=bits))


def _chunk(fourcc: bytes, body: bytes) -> bytes:
    pad = b"\x00" if len(body) & 1 else b""
    return fourcc + struct.pack("<I", len(body)) + body + pad


def build_wav_bytes(data: array, sample_rate: int, loop=None,
                    root_key: int = 60, name: str = "") -> bytes:
    """16 位单声道 WAV，带 smpl 块（循环点 + unity note）与 INFO 名称。"""
    pcm = array("h", data)
    if struct.pack("=h", 1) != struct.pack("<h", 1):
        pcm.byteswap()
    fmt_body = struct.pack("<HHIIHH", 1, 1, sample_rate,
                           sample_rate * 2, 2, 16)
    chunks = [_chunk(b"fmt ", fmt_body), _chunk(b"data", pcm.tobytes())]
    loops = []
    if loop and loop[1] > loop[0]:
        loops.append(struct.pack("<IIIIII", 0, 0, loop[0],
                                 max(loop[0], loop[1] - 1), 0, 0))
    smpl_body = struct.pack(
        "<IIIIIIIII", 0, 0, int(1e9 / max(1, sample_rate)), root_key,
        0, 0, 0, len(loops), 0) + b"".join(loops)
    chunks.append(_chunk(b"smpl", smpl_body))
    if name:
        inam = _chunk(b"INAM", name.encode("utf-8") + b"\x00")
        chunks.append(_chunk(b"LIST", b"INFO" + inam))
    body = b"WAVE" + b"".join(chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def sample_filename(sf, index: int) -> str:
    """导出文件名：序号_采样名_根音.wav（根音如 C4）。"""
    sh = sf.samples[index]
    safe = re.sub(r'[\\/:*?"<>|]', "_", sh.name).strip() or f"sample{index}"
    root = note_name(sh.original_pitch) if sh.original_pitch < 128 else "noroot"
    return f"{index:03d}_{safe}_{root}.wav"


def export_sample_wav(sf, index: int, out_path: str) -> str:
    sh = sf.samples[index]
    data = sf.read_sample(index)
    loop = None
    if sh.end_loop > sh.start_loop:
        loop = (sh.start_loop - sh.start, sh.end_loop - sh.start)
    root = sh.original_pitch if sh.original_pitch < 128 else 60
    blob = build_wav_bytes(data, sh.sample_rate or 44100, loop=loop,
                           root_key=root, name=sh.name)
    with open(out_path, "wb") as fh:
        fh.write(blob)
    return out_path


def export_samples_batch(sf, indices, out_dir: str, progress=None,
                         cancel=None) -> list:
    """批量导出采样。progress(done, total, 文件名)；cancel() 为 True
    时在采样之间中止并抛 InterruptedError（已写出的保留）。"""
    os.makedirs(out_dir, exist_ok=True)
    written = []
    indices = list(indices)
    for n, index in enumerate(indices):
        if cancel is not None and cancel():
            raise InterruptedError("cancelled")
        if progress is not None:
            progress(n, len(indices), sample_filename(sf, index))
        path = os.path.join(out_dir, sample_filename(sf, index))
        export_sample_wav(sf, index, path)
        written.append(path)
    if progress is not None:
        progress(len(indices), len(indices), "")
    return written
