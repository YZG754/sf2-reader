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


def main():
    paths = sys.argv[1:] or [p for p in DEFAULT_FILES if os.path.exists(p)]
    if not paths:
        print("没有可测的 SF2 文件，跳过")
        return 1
    for path in paths:
        check_file(path)
    check_corrupt(paths[0])
    check_batch(paths)
    check_wav_import_export(paths[-1])
    check_midi_export_roundtrip()
    check_batch_edit_and_history(paths[-1])
    print("\n全部测试通过 ✔")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
