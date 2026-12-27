"""核心功能测试：解析 / 导出 / 编辑往返 / 损坏文件。
用法：python tests/test_sf2.py [sf2文件...]
不传参数时用仓库外的默认素材路径（存在才测）。"""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sf2reader import EditSession, batch_export, export_text, open_soundfont
from sf2reader.synth import find_voices, render_note
from sf2reader.writer import save_soundfont

DEFAULT_FILES = [
    os.path.expanduser("~/workspace/soundfonts/GeneralUser-GS.sf2"),
    os.path.expanduser("~/workspace/your_files/Project_9_v5/TimGM6mb.sf2"),
]


def check_file(path):
    print(f"\n== {os.path.basename(path)} ==")
    sf = open_soundfont(path)
    print(f"预设 {len(sf.presets)}  乐器 {len(sf.instruments)}  "
          f"采样 {len(sf.samples)}  警告 {sf.warnings}")
    assert sf.presets and sf.instruments and sf.samples

    # 键位范围合理
    for p in sf.presets:
        lo, hi = sf.preset_key_range(p)
        assert 0 <= lo <= hi <= 127, (p.name, lo, hi)
    drums = [p for p in sf.presets if p.bank >= 128]
    if drums:
        lo, hi = sf.preset_key_range(drums[0])
        print(f"鼓组 {drums[0].name} 键位 {lo}-{hi}")
        assert hi - lo < 100, "鼓组键位范围应明显窄于全键盘"

    # 导出三种格式
    for fmt in ("txt", "csv", "json"):
        text = export_text(sf, fmt)
        assert len(text) > 100
    rows = json.loads(export_text(sf, "json"))
    assert len(rows) == len(sf.presets)
    assert set(rows[0]) >= {"bank", "patch", "name", "key_lo", "key_hi", "instruments"}
    print(f"导出 OK（{len(rows)} 行）")

    # 试音渲染
    preset = sf.sorted_presets()[0]
    voices = find_voices(sf, preset, 60, 100)
    print(f"预设 {preset.name} 中音 C 声部数 {len(voices)}")
    wav = render_note(sf, preset, 60, 100, duration=0.5)
    assert wav[:4] == b"RIFF" and len(wav) > 10000
    print(f"试音渲染 OK（{len(wav)} 字节 WAV）")

    # 编辑往返
    session = EditSession(sf)
    target = sf.sorted_presets()[0]
    old_name = target.name
    session.rename_preset(target, "测试改名")
    dup = session.set_preset_bank_patch(target, 0, 0)
    copied = session.copy_preset(target)
    session.delete_preset(copied)
    added = session.new_preset("新建测试", bank=0, patch=126)
    # 乐器区域编辑
    zone = None
    for ins in sf.instruments:
        for z in ins.zones:
            if z.gen(53) is not None:
                zone = z
                break
        if zone:
            break
    session.set_zone_key_range(zone, 36, 96)
    session.set_zone_vel_range(zone, 1, 120)
    session.set_zone_root_key(zone, 60)
    session.set_zone_fine_tune(zone, 15)
    session.set_zone_volume(zone, 60)
    session.set_zone_pan(zone, -200)
    session.set_zone_envelope(zone, attack=-8000, decay=-6000,
                              sustain=100, release=-5000)
    # 采样编辑
    session.rename_sample(0, "测试采样")
    sh = sf.samples[0]
    session.set_sample_loop(0, sh.start + 10, sh.start + 100)
    session.set_sample_original_pitch(0, 62, 5)
    # 撤销/重做
    assert session.undo() and session.redo()

    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "edited.sf2")
        save_soundfont(sf, out)
        sf2 = open_soundfont(out)
        names = [p.name for p in sf2.presets]
        assert "测试改名" in names, names[:5]
        assert "新建测试" in names
        assert sf2.samples[0].name == "测试采样"
        assert sf2.samples[0].original_pitch == 62
        assert sf2.samples[0].pitch_correction == 5
        assert sf2.samples[0].start_loop == sh.start + 10
        # 区域参数往返
        found = False
        for ins in sf2.instruments:
            for z in ins.zones:
                if z.key_range == (36, 96) and z.gen_amount(52) == 15:
                    assert z.vel_range == (1, 120)
                    assert z.gen_amount(58) == 60
                    assert z.gen_amount(48) == 60
                    assert z.gen_amount(17) == -200
                    assert z.gen_amount(34) == -8000
                    found = True
        assert found, "编辑后的区域参数未在重读文件中找到"
        assert len(sf2.presets) == len(sf.presets)
        assert len(sf2.samples) == len(sf.samples)
        # 采样数据一致
        assert bytes(sf2.read_sample(1)) == bytes(sf.read_sample(1))
        print(f"编辑往返 OK（重读预设 {len(sf2.presets)}，警告 {sf2.warnings}）")
        sf2.close()

        # 覆盖备份
        victim = os.path.join(tmp, "victim.sf2")
        shutil.copy2(path, victim)
        save_soundfont(sf, victim, backup=True)
        assert os.path.exists(victim + ".bak")
        print("覆盖自动备份 OK")

    sf.close()
    return True


def check_corrupt(path):
    print("\n== 损坏文件 ==")
    with tempfile.TemporaryDirectory() as tmp:
        truncated = os.path.join(tmp, "truncated.sf2")
        with open(path, "rb") as fh:
            head = fh.read(200000)
        with open(truncated, "wb") as fh:
            fh.write(head)
        sf = open_soundfont(truncated)  # 不应崩溃
        print(f"截断文件：预设 {len(sf.presets)}，警告 {sf.warnings[:4]}")
        sf.close()

        garbage = os.path.join(tmp, "garbage.sf2")
        with open(garbage, "wb") as fh:
            fh.write(b"not a soundfont at all" * 100)
        sf = open_soundfont(garbage)
        print(f"垃圾文件：预设 {len(sf.presets)}，警告 {sf.warnings}")
        assert sf.presets == [] and sf.warnings
        sf.close()


def check_batch(paths):
    print("\n== 批量导出 ==")
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in")
        sub = os.path.join(src, "sub")
        os.makedirs(sub)
        for i, p in enumerate(paths):
            shutil.copy2(p, os.path.join(sub if i else src, os.path.basename(p)))
        with open(os.path.join(src, "坏文件.sf2"), "wb") as fh:
            fh.write(b"junk")
        out = os.path.join(tmp, "out")
        result = batch_export(src, out, "csv", recursive=True)
        print(f"成功 {len(result['ok'])} 失败 {len(result['failed'])} "
              f"汇总 {result['summary']}")
        assert len(result["ok"]) == len(paths)
        assert len(result["failed"]) == 1
        assert os.path.exists(result["summary"])
        with open(result["summary"], encoding="utf-8-sig") as fh:
            summary = fh.read()
        assert "失败" in summary and "坏文件" in summary


def check_wav_import_export(path):
    """WAV 导入新建预设 -> 保存 -> 重读校验；采样导出 WAV 带循环点。"""
    import math
    import wave
    from array import array

    from sf2reader.edit import EditSession
    from sf2reader.synth import render_note
    from sf2reader.wav_io import export_sample_wav, parse_wav
    from sf2reader.writer import save_soundfont

    print("\n== WAV 导入/采样导出 ==")
    with tempfile.TemporaryDirectory() as tmp:
        sr, n = 44100, 22050
        left = array("h", [int(12000 * math.sin(2 * math.pi * 293.66 * i / sr))
                           for i in range(n)])
        right = array("h", [int(9000 * math.sin(2 * math.pi * 293.66 * i / sr))
                            for i in range(n)])
        inter = array("h", bytes(4 * n))
        inter[0::2] = left
        inter[1::2] = right
        wav_path = os.path.join(tmp, "testtone.wav")
        with wave.open(wav_path, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(inter.tobytes())
        wav = parse_wav(wav_path)
        wav["loop"] = (1000, 20000)
        wav["root_key"] = 62

        work = os.path.join(tmp, "work.sf2")
        shutil.copy2(path, work)
        sf = open_soundfont(work)
        session = EditSession(sf)
        preset = session.import_wav_preset(
            wav, name="TestTone", bank=0, key_lo=40, key_hi=90)
        out = os.path.join(tmp, "out.sf2")
        save_soundfont(sf, out)
        sf.close()

        sf2 = open_soundfont(out)
        found = [p for p in sf2.presets if p.name == "TestTone"]
        assert found, "导入的预设重读后不存在"
        assert sf2.preset_key_range(found[0]) == (40, 90)
        inst = sf2.instruments[found[0].instrument_indices()[0]]
        sidx = inst.sample_indices()
        assert len(sidx) == 2, sidx
        for index, original in zip(sidx, (left, right)):
            assert sf2.read_sample(index) == original, "采样数据不逐字节一致"
            sh = sf2.samples[index]
            assert (sh.start_loop - sh.start,
                    sh.end_loop - sh.start) == (1000, 20000)
            assert sh.original_pitch == 62
        rendered = render_note(sf2, found[0], 62, 110, duration=1.0,
                               release_at=0.8, use_cache=False)
        assert len(rendered) > 10000
        exported = os.path.join(tmp, "exported.wav")
        export_sample_wav(sf2, sidx[0], exported)
        back = parse_wav(exported)
        assert back["loop"] == (1000, 20000), back["loop"]
        assert back["root_key"] == 62
        assert back["channels"][0] == left
        sf2.close()
        print("WAV 导入往返 + 采样导出（smpl 循环/根音）OK")



def check_midi_export_roundtrip():
    """钢琴卷帘导出 MIDI -> 再导入，音符与速度一致。"""
    from sf2reader.midi import parse_midi_file, write_midi_file
    print("\n== MIDI 导出往返 ==")
    notes = [(0.0, 60, 100, 0.5), (0.5, 64, 90, 0.25), (0.75, 67, 80, 0.75),
             (1.0, 72, 127, 1.0), (2.0, 48, 64, 0.5)]
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "roll.mid")
        count = write_midi_file(path, notes, bpm=96)
        assert count == len(notes)
        back = parse_midi_file(path)
        assert abs(back["bpm"] - 96) < 0.5, back["bpm"]
        assert len(back["notes"]) == len(notes), back["notes"]
        for want, got in zip(sorted(notes), back["notes"]):
            assert abs(want[0] - got[0]) < 0.01, (want, got)
            assert want[1] == got[1] and want[2] == got[2], (want, got)
            assert abs(want[3] - got[3]) < 0.01, (want, got)
    print("MIDI 导出往返 OK（5 音符，96 BPM）")


def check_batch_edit_and_history(path):
    """批量编辑区域一步撤销；撤销历史跳转。"""
    print("\n== 批量编辑 / 撤销历史 ==")
    sf = open_soundfont(path)
    session = EditSession(sf)
    def fetch_zones():
        out = []
        for ins in sf.instruments:
            for z in ins.zones:
                if z.gen(53) is not None:
                    out.append(z)
            if len(out) >= 3:
                break
        return out[:3]

    zones = fetch_zones()
    assert len(zones) == 3
    before = [(z.gen_amount(48, 0), z.gen_amount(17, 0), z.key_range)
              for z in zones]
    count = session.batch_edit_zones(zones, {
        "attenuation": ("delta", 30),
        "pan": ("abs", -100),
        "fine_tune": ("delta", 5),
        "key_lo": ("delta", 2),
    })
    assert count == 3
    for z, (atten, _pan, (klo, khi)) in zip(zones, before):
        assert z.gen_amount(48, 0) == min(1440, atten + 30)
        assert z.gen_amount(17, 0) == -100
        assert z.key_range[0] == min(127, klo + 2)
    labels, current = session.history()
    assert current == 1 and len(labels) == 2, (labels, current)
    # 一步撤销恢复全部三个区域
    assert session.undo()
    zones = fetch_zones()  # 撤销恢复快照副本，区域对象需重取
    for z, (atten, pan, krange) in zip(zones, before):
        assert z.gen_amount(48, 0) == atten
        assert z.gen_amount(17, 0) == pan
        assert z.key_range == krange
    assert session.redo()
    zones = fetch_zones()
    assert zones[0].gen_amount(17, 0) == -100
    # 历史跳转：再做两步，跳回初始再跳回最新
    session.rename_preset(sf.presets[0], "历史测试")
    session.set_zone_pan(zones[0], 200)
    labels, current = session.history()
    assert len(labels) == 4 and current == 3, (labels, current)
    assert session.jump_to(0)
    assert sf.presets[0].name != "历史测试"
    assert session.jump_to(3)
    assert sf.presets[0].name == "历史测试"
    assert fetch_zones()[0].gen_amount(17, 0) == 200
    labels, current = session.history()
    assert current == 3
    sf.close()
    print("批量编辑一步撤销 + 历史跳转 OK")


def check_regressions(path):
    """生成器顺序、另存/覆盖后继续编辑、空位分配、撤销回到已保存状态、
    EXTENSIBLE WAV、根音 -1。"""
    import struct
    from array import array
    from sf2reader.model import Generator, Zone
    from sf2reader.wav_io import parse_wav

    print("\n== 回归 ==")
    zone = Zone([Generator(53, 0)])
    zone.set_gen(48, 10)
    zone.set_range(44, 1, 100)
    zone.set_range(43, 10, 20)
    assert [g.oper for g in zone.generators] == [43, 44, 48, 53]

    with tempfile.TemporaryDirectory() as tmp:
        work = os.path.join(tmp, "work.sf2")
        shutil.copy2(path, work)
        sf = open_soundfont(work)
        session = EditSession(sf)
        new = session.new_preset("n")
        used = [(p.bank, p.patch) for p in sf.presets]
        assert used.count((new.bank, new.patch)) == 1
        session.undo()
        assert not session.dirty

        tone = array("h", [1000, -1000] * 2000)
        session.import_wav_preset({"channels": [tone], "sample_rate": 44100,
                                   "loop": None, "root_key": None, "name": "t"})
        save_soundfont(sf, work, backup=True)          # 覆盖正在打开的文件
        session.mark_saved()
        assert sf.read_sample(len(sf.samples) - 1) == tone
        other = os.path.join(tmp, "other.sf2")
        save_soundfont(sf, other, adopt=True)          # 另存后转到新文件
        assert sf.path == other
        session.undo()
        save_soundfont(sf, other)
        session.redo()
        save_soundfont(sf, other)
        again = open_soundfont(other)
        assert again.read_sample(len(again.samples) - 1) == tone
        assert not again.warnings
        again.close()

        session.set_sample_loop(0, sf.samples[0].start, sf.samples[0].end)
        zone = next(z for i in sf.instruments for z in i.zones if z.gen(53))
        preset = next(p for p in sf.presets if find_voices(sf, p, 60, 100))
        sample, gens = find_voices(sf, preset, 60, 100)[0]
        a = render_note(sf, preset, 60, 100, duration=0.2, use_cache=False)
        for ins in sf.instruments:
            for z in ins.zones:
                z.set_gen(58, -1)                      # -1 = 不覆盖根音
        b = render_note(sf, preset, 60, 100, duration=0.2, use_cache=False)
        assert len(a) == len(b) and len(b) > 1000
        sf.close()

        wav = os.path.join(tmp, "x.wav")
        pcm = b"\x00\x00\x40" * 100                    # 24 位
        fmt = struct.pack("<HHIIHHHHI", 0xFFFE, 1, 48000, 144000, 3, 24, 22,
                          24, 0) + struct.pack("<H", 1) + b"\0" * 14
        body = (b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt
                + b"data" + struct.pack("<I", len(pcm)) + pcm)
        with open(wav, "wb") as fh:
            fh.write(b"RIFF" + struct.pack("<I", len(body)) + body)
        assert parse_wav(wav)["channels"][0][0] == 0x4000
    print("回归 OK")


def check_units():
    """人类单位换算（SF2 规范公式）+ 有效值继承解析。"""
    import math
    from sf2reader.model import Generator, Zone
    from sf2reader.units import (
        absolute_cents_to_hz, centibels_to_db, describe_generator,
        effective_generators, format_pan, format_timecents,
        pan_to_percent, seconds_to_timecents, timecents_to_seconds)

    print("\n== 人类单位 ==")
    assert timecents_to_seconds(0) == 1.0
    assert timecents_to_seconds(1200) == 2.0
    assert timecents_to_seconds(-1200) == 0.5
    assert abs(timecents_to_seconds(-12000) - 0.0009765625) < 1e-9
    assert abs(seconds_to_timecents(1.0)) < 1e-9
    assert abs(seconds_to_timecents(0.5) + 1200) < 1e-6
    assert centibels_to_db(100) == 10.0
    assert centibels_to_db(0) == 0.0
    assert pan_to_percent(-500) == -50.0 and pan_to_percent(500) == 50.0
    assert format_pan(0) == "C" and format_pan(-500) == "L 50%"
    assert format_pan(250) == "R 25%"
    assert abs(absolute_cents_to_hz(0) - 8.176) < 1e-9
    assert 19000 < absolute_cents_to_hz(13500) < 20000
    assert format_timecents(0) == "1.00 s"
    assert "10.0 dB" in describe_generator(48, 100)
    assert "L 50%" in describe_generator(17, -500)
    assert "+3 st" in describe_generator(51, 3)
    assert "-25¢" in describe_generator(52, -25)
    print("换算 OK（0tc=1s / -12000tc≈0.98ms / 100cB=10dB / pan L50-C-R50）")

    # 全局区域继承：区域没写的参数取全局，写了的覆盖，都没写取规范默认
    glob = Zone([Generator(48, 100), Generator(34, -6000)])
    zone = Zone([Generator(48, 30), Generator(53, 0)])
    eff = effective_generators([glob, zone], zone, 53)
    assert eff[48] == (30, "own"), eff[48]
    assert eff[34] == (-6000, "inherited"), eff[34]
    assert eff[17] == (0, "default"), eff[17]
    assert eff[8] == (13500, "default"), eff[8]
    print("有效值继承 OK（own/inherited/default）")


def check_blank_library():
    """新建空白库 → 导入生成 WAV → 保存 → 重读。"""
    import math
    import wave
    from array import array
    from sf2reader.parser import SoundFont
    from sf2reader.wav_io import parse_wav

    print("\n== 新建空白音色库 ==")
    with tempfile.TemporaryDirectory() as tmp:
        sr, n = 44100, 22050
        tone = array("h", [int(11000 * math.sin(2 * math.pi * 440 * i / sr))
                           for i in range(n)])
        wav_path = os.path.join(tmp, "tone.wav")
        with wave.open(wav_path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(tone.tobytes())

        sf = SoundFont.blank("BlankTest")
        assert sf.is_blank and not sf.presets and not sf.samples
        session = EditSession(sf)
        session.mark_unsaved()
        assert session.dirty
        preset = session.import_wav_preset(parse_wav(wav_path),
                                           name="BlankTone")
        assert [p.name for p in sf.presets] == ["BlankTone"]
        out = os.path.join(tmp, "blank.sf2")
        save_soundfont(sf, out, adopt=True)
        session.mark_saved()
        assert not session.dirty and sf.path == out and not sf.is_blank
        assert sf.read_sample(0) == tone

        again = open_soundfont(out)
        assert [p.name for p in again.presets] == ["BlankTone"]
        assert again.read_sample(0) == tone
        assert not again.warnings, again.warnings
        again.close()
        sf.close()
    print("空白库创建→导入 WAV→保存→重读 OK")


def check_backups():
    """首次 .bak 永不覆盖；时间戳备份保留最近 5 份；取消保存不动原文件。"""
    from datetime import datetime, timedelta
    from sf2reader.parser import SoundFont
    from sf2reader.writer import make_backup

    print("\n== 备份轮换 ==")
    with tempfile.TemporaryDirectory() as tmp:
        victim = os.path.join(tmp, "v.sf2")
        original = b"ORIGINAL" * 500
        with open(victim, "wb") as fh:
            fh.write(original)
        sf = SoundFont.blank("B")
        save_soundfont(sf, victim, backup=True)     # 首次：.bak = 原件
        assert open(victim + ".bak", "rb").read() == original
        first_saved = open(victim, "rb").read()
        save_soundfont(sf, victim, backup=True)     # 之后：时间戳备份
        assert open(victim + ".bak", "rb").read() == original, \
            "原始 .bak 被覆盖了"
        stamped = [f for f in os.listdir(tmp) if ".bak-" in f]
        assert len(stamped) == 1, stamped
        assert open(os.path.join(tmp, stamped[0]), "rb").read() == first_saved

        # 保留上限：连做 8 次带时间的备份，只剩最近 5 份时间戳 + 原始 .bak
        for i in range(8):
            make_backup(victim,
                        now=datetime(2026, 1, 1) + timedelta(seconds=i))
            with open(victim, "wb") as fh:
                fh.write(b"version%d" % i * 100)
        stamped = sorted(f for f in os.listdir(tmp) if ".bak-" in f)
        assert len(stamped) == 5, stamped
        assert open(victim + ".bak", "rb").read() == original

        # 取消保存：原文件逐字节不变、无临时文件残留
        before = open(victim, "rb").read()
        try:
            save_soundfont(sf, victim, backup=True, cancel=lambda: True)
            raise AssertionError("取消保存应抛 InterruptedError")
        except InterruptedError:
            pass
        assert open(victim, "rb").read() == before
        assert not [f for f in os.listdir(tmp)
                    if f.startswith(".sf2reader-")]
    print("备份 OK（原件可找回、时间戳保留 5 份、取消不动原文件）")


def check_filter_vibrato():
    """回退合成低通 + 颤音：高频分量被压、峰值不削波。"""
    import io
    import math
    import wave
    from array import array
    from sf2reader.parser import SoundFont

    print("\n== 回退合成滤波/颤音 ==")
    sr = 44100
    tone = array("h", [int(14000 * math.sin(2 * math.pi * 440 * i / sr)
                           + 7000 * math.sin(2 * math.pi * 3520 * i / sr))
                       for i in range(sr)])
    sf = SoundFont.blank("Synth")
    session = EditSession(sf)
    preset = session.import_wav_preset(
        {"name": "Synth", "channels": [tone], "sample_rate": sr,
         "root_key": 69, "loop": (0, sr)})

    def stats(wav):
        with wave.open(io.BytesIO(wav)) as wf:
            data = array("h", wf.readframes(wf.getnframes()))
        peak = max(map(abs, data)) / 32767
        left = data[0::2][sr // 2:]
        def goertzel(freq):
            return abs(sum(v * complex(math.cos(-2 * math.pi * freq * i / sr),
                                       math.sin(-2 * math.pi * freq * i / sr))
                           for i, v in enumerate(left))) * 2 / len(left) / 32767
        return peak, goertzel(3520)

    plain_peak, plain_hf = stats(render_note(
        sf, preset, 69, 110, duration=1.0, use_cache=False))
    zone = sf.instruments[0].zones[0]
    zone.set_gen(8, 8000)       # 截止 ≈830 Hz
    zone.set_gen(9, 0)          # Q 0 dB
    zone.set_gen(6, 50)         # 颤音 ±50 音分
    zone.set_gen(23, -6000)     # 颤音延迟 ≈31 ms
    zone.set_gen(24, 900)       # 颤音频率 ≈13.8 Hz
    peak, hf = stats(render_note(sf, preset, 69, 110, duration=1.0,
                                 use_cache=False))
    print(f"3520Hz 分量 {plain_hf:.4f} → {hf:.4f}，峰值 {peak:.3f}")
    assert hf < plain_hf * 0.2, "低通没有压住高频"
    assert peak <= 0.951, f"峰值削波 {peak}"


def check_progress_cancel(paths):
    """后台任务的进度回调与取消（批量导出 / 采样批量导出）。"""
    from sf2reader.wav_io import export_samples_batch

    print("\n== 进度/取消 ==")
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in")
        os.makedirs(src)
        for p in paths:
            shutil.copy2(p, os.path.join(src, os.path.basename(p)))
        seen = []
        result = batch_export(
            src, os.path.join(tmp, "out"), "csv",
            progress=lambda d, t, n: seen.append((d, t)),
            cancel=lambda: len(seen) >= 1)
        assert result["cancelled"], result
        assert seen and seen[0][1] == len(paths)
        print(f"批量导出取消 OK（进度回调 {seen[:2]}…）")

        sf = open_soundfont(paths[-1])
        try:
            export_samples_batch(sf, list(range(len(sf.samples))),
                                 os.path.join(tmp, "samples"),
                                 cancel=lambda: True)
            raise AssertionError("取消采样导出应抛 InterruptedError")
        except InterruptedError:
            pass
        sf.close()
    print("进度/取消 OK")


def main():
    check_units()
    check_blank_library()
    check_backups()
    check_filter_vibrato()
    paths = sys.argv[1:] or [p for p in DEFAULT_FILES if os.path.exists(p)]
    if not paths:
        print("没有可测的 SF2 文件，跳过文件相关测试")
        print("\n全部测试通过 ✔")
        return 0
    for path in paths:
        check_file(path)
    check_corrupt(paths[0])
    check_batch(paths)
    check_wav_import_export(paths[-1])
    check_midi_export_roundtrip()
    check_batch_edit_and_history(paths[-1])
    check_regressions(paths[-1])
    check_progress_cancel(paths)
    print("\n全部测试通过 ✔")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
