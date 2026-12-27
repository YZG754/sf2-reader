"""试音引擎：键盘 / 示例乐句 / 卷帘 / 单采样的播放，与界面分开。

每次发声由调用方给出 ctx = (sf, preset, font)：font 非空时用 FluidSynth
里对应的音色库，为 None 时用内置合成渲染 WAV 后交给 QMediaPlayer。
"""
from __future__ import annotations

import io
import os
import tempfile
import wave
from array import array

from PySide6.QtCore import (QElapsedTimer, QObject, QRunnable, Qt, QThreadPool,
                            QTimer, QUrl, QVariantAnimation, Signal)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from ..synth import (OUT_RATE, FluidSynth, note_cache, render_note,
                     render_notes, render_sample)

_HOLD_SEC = 12.0    # 内置合成：按住时最长发声时间（循环感知，短采样不空转）
_FADE_MS = 220      # 内置合成：松键淡出
_ROLL_CH = 1


class _Signals(QObject):
    done = Signal(object)


class _Task(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = _Signals()

    def run(self):
        try:
            result = self.fn()
        except Exception:
            result = b""
        try:
            self.signals.done.emit(result)
        except RuntimeError:    # 窗口已经关闭
            pass


def _wrap_loop(wav: bytes, loop_sec: float) -> bytes:
    """裁成正好一个循环长度，超出的尾音叠回开头，循环时无缝衔接。"""
    with wave.open(io.BytesIO(wav), "rb") as wf:
        data = array("h", wf.readframes(wf.getnframes()))
    size = max(2, int(loop_sec * OUT_RATE) * 2)
    body = data[:size]
    body.extend(array("h", bytes(2 * (size - len(body)))))
    for i, v in enumerate(data[size:size * 2]):
        body[i] = max(-32768, min(32767, body[i] + v))
    out = io.BytesIO()
    with wave.open(out, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(OUT_RATE)
        wf.writeframes(body.tobytes())
    return out.getvalue()


class AudioEngine(QObject):
    roll_position = Signal(float)   # 秒；-1 = 已停止

    def __init__(self, parent=None):
        super().__init__(parent)
        self.fluid = FluidSynth()
        self.bend = 0.0             # 半音
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(4)
        # 预渲染单独一条串行队列：多线程纯 Python 渲染会抢 GIL 饿死 UI
        self._prewarm_pool = QThreadPool(self)
        self._prewarm_pool.setMaxThreadCount(1)
        self._prewarm_gen = 0
        self._prewarm_timer = QTimer(self)
        self._prewarm_timer.setSingleShot(True)
        self._prewarm_timer.timeout.connect(self._run_prewarm)
        self._prewarm_args = None
        self._slots = [self._make_slot() for _ in range(24)]
        self._seq = 0
        self._pending = set()
        self._voices = {}           # key -> 当前按下的声部
        self._pedals = set()
        self._sustained = set()
        # 卷帘
        self._roll = None
        self._roll_slot = self._make_slot()
        self._roll_timer = QTimer(self)
        self._roll_timer.setTimerType(Qt.PreciseTimer)
        self._roll_timer.setInterval(5)
        self._roll_timer.timeout.connect(self._tick_roll)
        self._clock = QElapsedTimer()

    # ---------- 播放池 ----------
    def _make_slot(self):
        player = QMediaPlayer(self)
        out = QAudioOutput(self)
        player.setAudioOutput(out)
        return {"player": player, "out": out, "seq": 0, "path": None,
                "fade": None}

    def _play(self, slot, wav: bytes, loops: int = 1):
        if slot["fade"] is not None:
            slot["fade"].stop()
            slot["fade"] = None
        slot["player"].stop()
        slot["player"].setSource(QUrl())
        self._unlink(slot)
        fd, path = tempfile.mkstemp(prefix="sf2reader-", suffix=".wav")
        with os.fdopen(fd, "wb") as fh:
            fh.write(wav)
        self._seq += 1
        slot.update(seq=self._seq, path=path)
        slot["out"].setVolume(1.0)
        slot["player"].setLoops(loops)
        slot["player"].setSource(QUrl.fromLocalFile(path))
        slot["player"].play()
        return slot

    @staticmethod
    def _unlink(slot):
        if slot["path"]:
            try:
                os.unlink(slot["path"])
            except OSError:
                pass
            slot["path"] = None

    def _free_slot(self):
        for slot in self._slots:
            if slot["player"].playbackState() != QMediaPlayer.PlayingState:
                return slot
        return min(self._slots, key=lambda s: s["seq"])

    def _fade(self, slot, seq):
        if slot["seq"] != seq or slot["fade"] is not None:
            return
        anim = QVariantAnimation(self)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setDuration(_FADE_MS)
        anim.valueChanged.connect(lambda v: slot["out"].setVolume(float(v)))
        anim.finished.connect(slot["player"].stop)
        slot["fade"] = anim
        anim.start()

    def _render(self, fn, done):
        task = _Task(fn)
        signals = task.signals
        # 结果送达前保住信号对象：任务结束即销毁的话，结果会丢
        self._pending.add(signals)

        def deliver(result):
            self._pending.discard(signals)
            done(result)

        signals.done.connect(deliver)
        self._pool.start(task)

    # ---------- 键盘 ----------
    def note_on(self, ctx, key: int, vel: int):
        sf, preset, font = ctx
        self._sustained.discard(key)
        if key in self._voices:
            self._release(key)
        voice = {"slot": None, "seq": 0, "released": False, "fluid": bool(font),
                 "drum": preset.bank >= 128}
        self._voices[key] = voice
        if font:
            self.fluid.program_select(preset.bank, preset.patch, font)
            self.fluid.note_on(key, vel)
            return
        bend = self.bend

        def done(wav):
            # 渲染期间又按了同一个键：旧结果作废
            if not wav or self._voices.get(key, voice) is not voice:
                return
            slot = self._play(self._free_slot(), wav)
            voice.update(slot=slot, seq=slot["seq"])
            if voice["released"] and not voice["drum"]:
                QTimer.singleShot(150, lambda: self._fade(slot, voice["seq"]))

        def fn():
            return render_note(sf, preset, key, vel, duration=_HOLD_SEC,
                               release_at=None, bend_semitones=bend)

        cached = note_cache.get(sf, preset, key, vel, _HOLD_SEC, None, bend)
        if cached is not None:
            done(cached)
        else:
            self._render(fn, done)

    def note_off(self, key: int):
        if self._pedals:
            if key in self._voices:
                self._sustained.add(key)
            return
        self._release(key)

    def _release(self, key: int):
        voice = self._voices.pop(key, None)
        if voice is None:
            return
        voice["released"] = True
        if voice["fluid"]:
            self.fluid.note_off(key)
        elif voice["slot"] is not None and not voice["drum"]:
            self._fade(voice["slot"], voice["seq"])

    def set_pedal(self, source: str, on: bool):
        """延音踏板：按钮与空格各算一个来源，全部松开才释放。"""
        if on:
            self._pedals.add(source)
            return
        self._pedals.discard(source)
        if not self._pedals:
            for key in list(self._sustained):
                self._release(key)
            self._sustained.clear()

    def set_bend(self, semitones: float):
        self.bend = semitones
        value = int(semitones / 2.0 * 8191)
        self.fluid.pitch_bend(value, 0)
        self.fluid.pitch_bend(value, _ROLL_CH)

    def prewarm(self, sf, preset, vel: int):
        """内置合成：选中预设后先渲染常用音，第一次弹就不用等。
        延迟 500ms 再开始（让打开/切换先落定），串行渲染，换预设后
        旧任务自动作废——避免多线程渲染抢 GIL 把界面卡住。"""
        self._prewarm_gen += 1
        self._prewarm_args = (self._prewarm_gen, sf, preset, vel)
        self._prewarm_timer.start(500)

    def _run_prewarm(self):
        if not self._prewarm_args:
            return
        gen, sf, preset, vel = self._prewarm_args

        def work():
            for key in (60, 64, 67, 72):
                if gen != self._prewarm_gen:
                    return b""
                if note_cache.get(sf, preset, key, vel, _HOLD_SEC,
                                  None, 0.0) is None:
                    try:
                        render_note(
                            sf, preset, key, vel, duration=_HOLD_SEC,
                            release_at=None, bend_semitones=0.0,
                            cancel=lambda: gen != self._prewarm_gen)
                    except InterruptedError:
                        return b""
            return b""

        task = _Task(work)
        self._pending.add(task.signals)
        task.signals.done.connect(
            lambda _r: self._pending.discard(task.signals))
        self._prewarm_pool.start(task)

    def cancel_prewarm(self):
        """暂停预渲染（后台打开/保存/导出时让出 CPU 给任务线程）。"""
        self._prewarm_gen += 1
        self._prewarm_timer.stop()

    # ---------- 单采样 ----------
    def play_sample(self, sf, row: int, started):
        def done(wav):
            if wav:
                slot = self._play(self._free_slot(), wav)
                started(slot, slot["seq"])

        self._render(lambda: render_sample(sf, row), done)

    # ---------- 卷帘循环 ----------
    @property
    def rolling(self) -> bool:
        return self._roll is not None

    def start_roll(self, get_state):
        """get_state() -> (ctx, notes[(起点秒,键,力度,时长秒)], 循环秒数)"""
        self.stop_roll()
        ctx, notes, length = get_state()
        roll = {"get": get_state, "last": -1e-9, "cycle": 0, "off": [],
                "ready": bool(ctx[2])}
        self._roll = roll
        if ctx[2]:
            self.fluid.program_select(ctx[1].bank, ctx[1].patch, ctx[2],
                                      _ROLL_CH)
            self._clock.start()
        else:
            sf, preset, _font = ctx
            bend = self.bend
            notes = [n for n in notes if n[0] < length]

            def done(wav):
                if self._roll is not roll:
                    return
                if wav:
                    self._play(self._roll_slot, wav, QMediaPlayer.Infinite)
                roll["ready"] = True
                self._clock.start()

            self._render(lambda: _wrap_loop(render_notes(
                sf, preset, notes, tail=0.3, bend_semitones=bend), length), done)
        self._roll_timer.start()

    def _tick_roll(self):
        roll = self._roll
        if roll is None or not roll["ready"]:
            return
        ctx, notes, length = roll["get"]()
        elapsed = self._clock.elapsed() / 1000.0
        cycle, pos = divmod(elapsed, length)
        self.roll_position.emit(pos)
        if not ctx[2]:
            return
        if cycle != roll["cycle"]:
            self.fluid.program_select(ctx[1].bank, ctx[1].patch, ctx[2],
                                      _ROLL_CH)
            roll.update(cycle=cycle, last=-1e-9)
        pending = []
        for end, key in roll["off"]:
            if elapsed >= end:
                self.fluid.note_off(key, _ROLL_CH)
            else:
                pending.append((end, key))
        for start, key, vel, dur in notes:
            if start < length and roll["last"] < start <= pos:
                self.fluid.note_on(key, vel, _ROLL_CH)
                pending.append((cycle * length + min(start + dur, length) - 0.005,
                                key))
        roll.update(off=pending, last=pos)

    def stop_roll(self):
        if self._roll is None:
            return
        self._roll = None
        self._roll_timer.stop()
        self._roll_slot["player"].stop()
        self.fluid.all_notes_off(_ROLL_CH)
        self.roll_position.emit(-1.0)

    # ---------- 收尾 ----------
    def panic(self):
        """立刻停掉所有声音（换文件、撤销、关闭时）。"""
        self.cancel_prewarm()
        self.stop_roll()
        self._voices.clear()
        self._sustained.clear()
        self.fluid.all_notes_off(0, hard=True)
        for slot in self._slots:
            slot["player"].stop()

    def close(self):
        self.panic()
        self._pool.clear()
        self._prewarm_pool.clear()
        self._pool.waitForDone(2000)
        self._prewarm_pool.waitForDone(2000)
        for slot in [*self._slots, self._roll_slot]:
            slot["player"].setSource(QUrl())
            self._unlink(slot)
        self.fluid.close()
