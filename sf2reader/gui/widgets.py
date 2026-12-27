"""自定义控件：钢琴键盘 / 波形 / 钢琴卷帘。简洁但精致的视觉风格。"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..i18n import tr
from .controls import mix
from .theme import palette


def _c(name):
    return QColor(palette()[name])

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
BLACK = {1, 3, 6, 8, 10}


def note_name(key: int) -> str:
    return f"{NOTE_NAMES[key % 12]}{key // 12 - 1}"


class PianoWidget(QWidget):
    """钢琴键盘：鼠标弹奏，高亮当前预设有声音的键位。"""
    note_on = Signal(int)
    note_off = Signal(int)

    LOW, HIGH = 21, 108  # A0..C8

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(118)
        self.setMouseTracking(True)
        self.sounding = (0, 127)
        self.pressed = set()
        self._mouse_key = None
        self._glow = {}     # 键 -> 松开后的余晖 1→0
        self._glow_timer = QTimer(self)
        self._glow_timer.setInterval(16)
        self._glow_timer.timeout.connect(self._decay_glow)

    def _decay_glow(self):
        self._glow = {k: v * 0.86 for k, v in self._glow.items() if v > 0.06}
        if not self._glow:
            self._glow_timer.stop()
        self.update()

    def _key_color(self, key, base):
        if key in self.pressed:
            return _c("accent")
        t = self._glow.get(key, 0.0)
        return mix(_c(base), _c("accent"), t) if t else _c(base)

    def release_all(self):
        for key in list(self.pressed):
            self.release(key)
        self._mouse_key = None

    def set_sounding_range(self, lo: int, hi: int) -> None:
        self.sounding = (lo, hi)
        self.update()

    def _white_keys(self):
        return [k for k in range(self.LOW, self.HIGH + 1) if k % 12 not in BLACK]

    def _key_rects(self):
        whites = self._white_keys()
        w = self.width() / len(whites)
        rects = {}
        for i, k in enumerate(whites):
            rects[k] = QRect(int(i * w), 0, int(w) + 1, self.height())
        white_index = {k: i for i, k in enumerate(whites)}
        bw = w * 0.62
        for k in range(self.LOW, self.HIGH + 1):
            if k % 12 in BLACK and (k - 1) in white_index:
                x = (white_index[k - 1] + 1) * w - bw / 2
                rects[k] = QRect(int(x), 0, int(bw), int(self.height() * 0.62))
        return rects

    def _key_at(self, pos: QPoint):
        rects = self._key_rects()
        for k in range(self.HIGH, self.LOW - 1, -1):
            if k % 12 in BLACK and rects[k].contains(pos):
                return k
        for k, r in rects.items():
            if k % 12 not in BLACK and r.contains(pos):
                return k
        return None

    def press(self, key: int, emit: bool = True) -> None:
        if key not in self.pressed:
            self.pressed.add(key)
            self.update()
            if emit:
                self.note_on.emit(key)

    def release(self, key: int, emit: bool = True) -> None:
        if key in self.pressed:
            self.pressed.discard(key)
            self._glow[key] = 1.0
            self._glow_timer.start()
            self.update()
            if emit:
                self.note_off.emit(key)

    def mousePressEvent(self, event):
        key = self._key_at(event.position().toPoint())
        if key is not None:
            self._mouse_key = key
            self.press(key)

    def mouseMoveEvent(self, event):
        if self._mouse_key is not None and event.buttons() & Qt.LeftButton:
            key = self._key_at(event.position().toPoint())
            if key is not None and key != self._mouse_key:
                self.release(self._mouse_key)
                self._mouse_key = key
                self.press(key)

    def mouseReleaseEvent(self, event):
        if self._mouse_key is not None:
            self.release(self._mouse_key)
            self._mouse_key = None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rects = self._key_rects()
        lo, hi = self.sounding
        font = QFont()
        font.setPixelSize(9)
        painter.setFont(font)
        for k in range(self.LOW, self.HIGH + 1):
            if k % 12 in BLACK:
                continue
            r = rects[k]
            color = self._key_color(
                k, "white_key" if lo <= k <= hi else "white_key_off")
            painter.fillRect(r, color)
            painter.setPen(QPen(_c("line"), 1))
            painter.drawRect(r.adjusted(0, 0, -1, -1))
            if k % 12 == 0:
                painter.setPen(_c("muted"))
                painter.drawText(r.adjusted(0, 0, 0, -4),
                                 Qt.AlignHCenter | Qt.AlignBottom, note_name(k))
        for k in range(self.LOW, self.HIGH + 1):
            if k % 12 not in BLACK:
                continue
            r = rects[k]
            color = self._key_color(
                k, "black_key" if lo <= k <= hi else "black_key_off")
            painter.fillRect(r, color)
            painter.setPen(QPen(_c("black_key_edge"), 1))
            painter.drawRect(r.adjusted(0, 0, -1, -1))
        painter.end()


class WaveformWidget(QWidget):
    """采样波形 + 循环点标记。滚轮缩放、拖动平移、播放头。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(96)
        self.data = None
        self.loop = None
        self.title = ""
        self.view_start = 0
        self.view_len = 0
        self.playhead = None
        self._drag_x = None
        self._drag_start = 0
        self.setMouseTracking(True)

    def set_sample(self, data, loop=None, title=""):
        self.data = data
        self.loop = loop
        self.title = title
        self.view_start = 0
        self.view_len = len(data) if data else 0
        self.playhead = None
        self.update()

    def _clamp_view(self):
        n = len(self.data) if self.data else 0
        if n == 0:
            self.view_start, self.view_len = 0, 0
            return
        self.view_len = max(64, min(n, self.view_len or n))
        self.view_start = max(0, min(n - self.view_len, self.view_start))

    def zoom(self, factor: float, center_frac: float = 0.5):
        if not self.data:
            return
        n = len(self.data)
        old_len = self.view_len or n
        center = self.view_start + old_len * center_frac
        self.view_len = int(max(64, min(n, old_len / factor)))
        self.view_start = int(center - self.view_len * center_frac)
        self._clamp_view()
        self.update()

    def zoom_fit(self):
        if self.data:
            self.view_start = 0
            self.view_len = len(self.data)
            self.update()

    def set_playhead(self, pos):
        self.playhead = pos
        self.update()

    def wheelEvent(self, event):
        if not self.data:
            return
        rect = self.rect().adjusted(6, 6, -6, -6)
        frac = (event.position().x() - rect.left() - 4) / max(1, rect.width() - 8)
        factor = 1.25 if event.angleDelta().y() > 0 else 0.8
        self.zoom(factor, max(0.0, min(1.0, frac)))
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_x = event.position().x()
            self._drag_start = self.view_start

    def mouseMoveEvent(self, event):
        if self._drag_x is None or not self.data:
            return
        rect = self.rect().adjusted(6, 6, -6, -6)
        width = max(1, rect.width() - 8)
        delta = (event.position().x() - self._drag_x) / width * self.view_len
        self.view_start = int(self._drag_start - delta)
        self._clamp_view()
        self.update()

    def mouseReleaseEvent(self, event):
        self._drag_x = None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(6, 6, -6, -6)
        painter.fillRect(self.rect(), _c("surface"))
        painter.setPen(QPen(_c("line"), 1))
        painter.drawRoundedRect(rect, 8, 8)
        if not self.data:
            painter.setPen(_c("muted"))
            painter.drawText(rect, Qt.AlignCenter, tr("waveform_empty"))
            painter.end()
            return
        self._clamp_view()
        n = len(self.data)
        start, vlen = self.view_start, self.view_len
        width = rect.width() - 8
        left = rect.left() + 4

        def x_of(pos):
            return left + (pos - start) / max(1, vlen) * width

        if self.loop and self.loop[1] > self.loop[0]:
            lx0 = max(left, x_of(self.loop[0]))
            lx1 = min(left + width, x_of(self.loop[1]))
            if lx1 > lx0:
                shade = _c("loop")
                shade.setAlpha(36)
                painter.fillRect(int(lx0), rect.top() + 4,
                                 int(lx1 - lx0), rect.height() - 8, shade)
        mid = rect.center().y()
        painter.setPen(QPen(_c("line"), 1))
        painter.drawLine(left, mid, left + width, mid)
        painter.setPen(QPen(_c("accent"), 1))
        for x in range(width):
            s0 = start + x * vlen // width
            s1 = max(s0 + 1, start + (x + 1) * vlen // width)
            peak = 0
            step = max(1, (s1 - s0) // 64)
            for i in range(s0, min(s1, n), step):
                peak = max(peak, abs(self.data[i]))
            h = peak / 32768.0 * (rect.height() / 2 - 8)
            painter.drawLine(left + x, int(mid - h), left + x, int(mid + h))
        if self.loop:
            for pos, label in ((self.loop[0], tr("loop_start")),
                               (self.loop[1], tr("loop_end"))):
                x = x_of(pos)
                if left - 2 <= x <= left + width + 2:
                    painter.setPen(QPen(_c("loop"), 1, Qt.DashLine))
                    painter.drawLine(int(x), rect.top() + 4,
                                     int(x), rect.bottom() - 4)
                    painter.setPen(_c("loop"))
                    painter.drawText(int(x) + 3, rect.top() + 14, label)
        if self.playhead is not None:
            x = x_of(self.playhead)
            if left <= x <= left + width:
                painter.setPen(QPen(_c("accent_text"), 2))
                painter.drawLine(int(x), rect.top() + 3,
                                 int(x), rect.bottom() - 3)
        if self.title:
            painter.setPen(_c("muted"))
            painter.drawText(rect.adjusted(8, 4, -8, 0),
                             Qt.AlignRight | Qt.AlignBottom, self.title)
        if vlen < n:
            painter.setPen(_c("muted"))
            painter.drawText(rect.adjusted(8, 0, -8, -4),
                             Qt.AlignLeft | Qt.AlignBottom,
                             f"{start}–{start + vlen} / {n}")
        painter.end()


class PianoRollWidget(QWidget):
    """钢琴卷帘：点击画音符，拖动移动，拖右边缘改长短，
    滚轮改选中音符力度，右键删除。横轴时间（拍），纵轴音高。"""
    notes_changed = Signal()
    note_preview = Signal(int, int)  # key, vel

    ROW_H = 14
    BEAT_W = 56
    LOW, HIGH = 21, 108

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight((self.HIGH - self.LOW + 1) * self.ROW_H)
        self.setMinimumWidth(720)
        self.setMouseTracking(True)
        self.notes = []       # [start_beat, key, vel, dur_beat]
        self.bpm = 120.0
        self.loop_beats = 8.0
        self.selected = None
        self._drag = None     # (mode, index, offset_beat, offset_key)
        self.playhead = None  # 拍

    def set_playhead(self, seconds):
        self.playhead = None if seconds < 0 else seconds * self.bpm / 60.0
        self.update()

    def _fit_width(self):
        end = max([self.loop_beats] + [n[0] + n[3] for n in self.notes])
        self.setMinimumWidth(max(720, int(self._x(end)) + 40))

    # 坐标换算
    def _x(self, beat):
        return 44 + beat * self.BEAT_W

    def _beat(self, x):
        return max(0.0, (x - 44) / self.BEAT_W)

    def _y(self, key):
        return (self.HIGH - key) * self.ROW_H

    def _key(self, y):
        return max(self.LOW, min(self.HIGH, self.HIGH - int(y // self.ROW_H)))

    def _snap(self, beat):
        return round(beat * 4) / 4.0  # 十六分音符吸附

    def set_notes_seconds(self, notes_sec, bpm):
        self.bpm = bpm or 120.0
        spb = 60.0 / self.bpm
        self.notes = [[s / spb, k, v, max(0.25, d / spb)] for s, k, v, d in notes_sec]
        if self.notes:
            end = max(n[0] + n[3] for n in self.notes)
            self.loop_beats = max(4.0, float(int(end) + 1))
        self.selected = None
        self._fit_width()
        self.update()
        self.notes_changed.emit()

    def notes_seconds(self):
        spb = 60.0 / self.bpm
        return [(n[0] * spb, n[1], n[2], n[3] * spb) for n in self.notes]

    def _note_at(self, pos):
        for i in range(len(self.notes) - 1, -1, -1):
            s, k, _v, d = self.notes[i]
            rect = QRect(int(self._x(s)), self._y(k), int(d * self.BEAT_W), self.ROW_H)
            if rect.contains(pos):
                edge = pos.x() >= rect.right() - 7
                return i, edge
        return None, False

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        idx, edge = self._note_at(pos)
        if event.button() == Qt.RightButton:
            if idx is not None:
                del self.notes[idx]
                self.selected = None
                self.update()
                self.notes_changed.emit()
            return
        if idx is not None:
            self.selected = idx
            mode = "resize" if edge else "move"
            self._drag = (mode, idx, self._beat(pos.x()) - self.notes[idx][0],
                          self._key(pos.y()) - self.notes[idx][1])
            self.note_preview.emit(self.notes[idx][1], self.notes[idx][2])
        else:
            beat = self._snap(self._beat(pos.x()))
            key = self._key(pos.y())
            self.notes.append([beat, key, 100, 1.0])
            self.selected = len(self.notes) - 1
            self._drag = ("resize", self.selected, 0.0, 0)
            self.note_preview.emit(key, 100)
            self.notes_changed.emit()
        self.update()

    def mouseMoveEvent(self, event):
        if not self._drag or not (event.buttons() & Qt.LeftButton):
            return
        mode, idx, off_beat, off_key = self._drag
        if idx >= len(self.notes):
            return
        pos = event.position().toPoint()
        note = self.notes[idx]
        if mode == "move":
            note[0] = self._snap(self._beat(pos.x()) - off_beat)
            note[1] = max(self.LOW, min(self.HIGH, self._key(pos.y()) + off_key))
        else:
            end = self._snap(self._beat(pos.x()))
            note[3] = max(0.25, end - note[0])
        self.update()
        self.notes_changed.emit()

    def mouseReleaseEvent(self, event):
        self._drag = None

    def wheelEvent(self, event):
        if self.selected is not None and self.selected < len(self.notes):
            delta = 4 if event.angleDelta().y() > 0 else -4
            note = self.notes[self.selected]
            note[2] = max(1, min(127, note[2] + delta))
            self.update()
            self.notes_changed.emit()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), _c("surface"))
        font = QFont()
        font.setPixelSize(9)
        painter.setFont(font)
        # 行
        for key in range(self.LOW, self.HIGH + 1):
            y = self._y(key)
            if key % 12 in BLACK:
                painter.fillRect(44, y, self.width() - 44, self.ROW_H,
                                 _c("roll_black_row"))
            painter.setPen(QPen(_c("line"), 1))
            painter.drawLine(44, y, self.width(), y)
            if key % 12 == 0:
                painter.setPen(_c("muted"))
                painter.drawText(4, y + self.ROW_H - 3, note_name(key))
        # 拍线
        beat = 0.0
        while self._x(beat) < self.width():
            x = int(self._x(beat))
            is_bar = abs(beat % 4) < 0.01
            painter.setPen(QPen(_c("roll_bar") if is_bar else _c("line"), 1))
            painter.drawLine(x, 0, x, self.height())
            if is_bar:
                painter.setPen(_c("muted"))
                painter.drawText(x + 3, 12, str(int(beat // 4) + 1))
            beat += 1.0
        # 循环范围
        lx = int(self._x(self.loop_beats))
        painter.setPen(QPen(_c("accent"), 1, Qt.DashLine))
        painter.drawLine(lx, 0, lx, self.height())
        if self.playhead is not None:
            x = int(self._x(self.playhead))
            painter.setPen(QPen(_c("loop"), 2))
            painter.drawLine(x, 0, x, self.height())
        # 音符
        for i, (s, k, v, d) in enumerate(self.notes):
            rect = QRect(int(self._x(s)) + 1, self._y(k) + 2,
                         max(8, int(d * self.BEAT_W) - 2), self.ROW_H - 4)
            alpha = 120 + int(v / 127 * 135)
            color = _c("accent")
            color.setAlpha(alpha)
            painter.setBrush(color)
            painter.setPen(QPen(_c("ink") if i == self.selected else _c("accent").darker(120), 1))
            painter.drawRoundedRect(rect, 3, 3)
        painter.end()
