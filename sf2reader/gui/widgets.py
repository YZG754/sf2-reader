"""自定义控件：钢琴键盘 / 波形 / 钢琴卷帘。简洁但精致的视觉风格。"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..i18n import tr

INK = QColor("#26221d")
MUTED = QColor("#8a8175")
ACCENT = QColor("#b07d2b")       # 黄铜色
ACCENT_SOFT = QColor("#e8dcc4")
SURFACE = QColor("#fbf9f5")
LINE = QColor("#e3ddd2")
BLACK_KEY = QColor("#2e2a25")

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
            if k in self.pressed:
                color = ACCENT
            elif lo <= k <= hi:
                color = QColor("#ffffff")
            else:
                color = QColor("#efe9df")
            painter.fillRect(r, color)
            painter.setPen(QPen(LINE, 1))
            painter.drawRect(r.adjusted(0, 0, -1, -1))
            if k % 12 == 0:
                painter.setPen(MUTED)
                painter.drawText(r.adjusted(0, 0, 0, -4),
                                 Qt.AlignHCenter | Qt.AlignBottom, note_name(k))
        for k in range(self.LOW, self.HIGH + 1):
            if k % 12 not in BLACK:
                continue
            r = rects[k]
            if k in self.pressed:
                color = ACCENT
            elif lo <= k <= hi:
                color = BLACK_KEY
            else:
                color = QColor("#a79c8c")
            painter.fillRect(r, color)
            painter.setPen(QPen(QColor("#1c1915"), 1))
            painter.drawRect(r.adjusted(0, 0, -1, -1))
        painter.end()


class WaveformWidget(QWidget):
    """采样波形 + 循环点标记。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(96)
        self.data = None          # array('h')
        self.loop = None          # (start, end) 相对采样起点
        self.title = ""

    def set_sample(self, data, loop=None, title=""):
        self.data = data
        self.loop = loop
        self.title = title
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(6, 6, -6, -6)
        painter.fillRect(self.rect(), SURFACE)
        painter.setPen(QPen(LINE, 1))
        painter.drawRoundedRect(rect, 8, 8)
        if not self.data:
            painter.setPen(MUTED)
            painter.drawText(rect, Qt.AlignCenter, tr("waveform_empty"))
            painter.end()
            return
        mid = rect.center().y()
        painter.setPen(QPen(LINE, 1))
        painter.drawLine(rect.left() + 4, mid, rect.right() - 4, mid)
        n = len(self.data)
        width = rect.width() - 8
        painter.setPen(QPen(ACCENT, 1))
        for x in range(width):
            start = x * n // width
            end = max(start + 1, (x + 1) * n // width)
            peak = 0
            step = max(1, (end - start) // 64)
            for i in range(start, min(end, n), step):
                peak = max(peak, abs(self.data[i]))
            h = peak / 32768.0 * (rect.height() / 2 - 8)
            painter.drawLine(rect.left() + 4 + x, int(mid - h),
                             rect.left() + 4 + x, int(mid + h))
        if self.loop and n:
            for pos, label in ((self.loop[0], tr("loop_start")),
                               (self.loop[1], tr("loop_end"))):
                x = rect.left() + 4 + int(pos / n * width)
                painter.setPen(QPen(QColor("#3f7d6b"), 1, Qt.DashLine))
                painter.drawLine(x, rect.top() + 4, x, rect.bottom() - 4)
                painter.setPen(QColor("#3f7d6b"))
                painter.drawText(x + 3, rect.top() + 14, label)
        if self.title:
            painter.setPen(MUTED)
            painter.drawText(rect.adjusted(8, 4, -8, 0),
                             Qt.AlignRight | Qt.AlignTop, self.title)
        painter.end()


class PianoRollWidget(QWidget):
    """钢琴卷帘：点击画音符，拖动移动，拖右边缘改长短，
    滚轮改选中音符力度，右键删除。横轴时间（拍），纵轴音高。"""
    notes_changed = Signal()
    note_preview = Signal(int, int)  # key, vel

    ROW_H = 14
    BEAT_W = 56
    LOW, HIGH = 36, 96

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
        painter.fillRect(self.rect(), SURFACE)
        font = QFont()
        font.setPixelSize(9)
        painter.setFont(font)
        # 行
        for key in range(self.LOW, self.HIGH + 1):
            y = self._y(key)
            if key % 12 in BLACK:
                painter.fillRect(44, y, self.width() - 44, self.ROW_H,
                                 QColor("#f1ece2"))
            painter.setPen(QPen(LINE, 1))
            painter.drawLine(44, y, self.width(), y)
            if key % 12 == 0:
                painter.setPen(MUTED)
                painter.drawText(4, y + self.ROW_H - 3, note_name(key))
        # 拍线
        beat = 0.0
        while self._x(beat) < self.width():
            x = int(self._x(beat))
            is_bar = abs(beat % 4) < 0.01
            painter.setPen(QPen(QColor("#cfc6b4") if is_bar else LINE, 1))
            painter.drawLine(x, 0, x, self.height())
            if is_bar:
                painter.setPen(MUTED)
                painter.drawText(x + 3, 12, str(int(beat // 4) + 1))
            beat += 1.0
        # 循环范围
        lx = int(self._x(self.loop_beats))
        painter.setPen(QPen(ACCENT, 1, Qt.DashLine))
        painter.drawLine(lx, 0, lx, self.height())
        # 音符
        for i, (s, k, v, d) in enumerate(self.notes):
            rect = QRect(int(self._x(s)) + 1, self._y(k) + 2,
                         max(8, int(d * self.BEAT_W) - 2), self.ROW_H - 4)
            alpha = 120 + int(v / 127 * 135)
            color = QColor(ACCENT)
            color.setAlpha(alpha)
            painter.setBrush(color)
            painter.setPen(QPen(INK if i == self.selected else ACCENT.darker(120), 1))
            painter.drawRoundedRect(rect, 3, 3)
        painter.end()
