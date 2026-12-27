"""自绘控件与动效：按钮、分段切换、页面淡入、平滑滚动、预设列表样式。"""
from __future__ import annotations

from PySide6.QtCore import (QEasingCurve, QEvent, QObject, QPropertyAnimation,
                            QRectF, QSize, Qt, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QGraphicsOpacityEffect,
                               QPushButton, QStackedWidget, QStyle,
                               QStyledItemDelegate, QWidget)

from .theme import palette

EASE = QEasingCurve.OutCubic


def mix(a, b, t: float) -> QColor:
    a, b = QColor(a), QColor(b)
    return QColor(*(int(x + (y - x) * t) for x, y in zip(
        (a.red(), a.green(), a.blue()), (b.red(), b.green(), b.blue()))))


def animator(parent, duration, on_value):
    anim = QVariantAnimation(parent)
    anim.setDuration(duration)
    anim.setEasingCurve(EASE)
    anim.valueChanged.connect(on_value)
    return anim


def run(anim, start, end):
    anim.stop()
    anim.setStartValue(float(start))
    anim.setEndValue(float(end))
    anim.start()


class Button(QPushButton):
    """圆角按钮：悬停、按下有过渡。objectName="primary" 为强调色。"""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self._hover = 0.0
        self._down = 0.0
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self._hover_anim = animator(self, 160, self._set_hover)
        self._down_anim = animator(self, 120, self._set_down)
        self.pressed.connect(lambda: run(self._down_anim, self._down, 1))
        self.released.connect(lambda: run(self._down_anim, self._down, 0))

    def _set_hover(self, v):
        self._hover = v
        self.update()

    def _set_down(self, v):
        self._down = v
        self.update()

    def enterEvent(self, event):
        run(self._hover_anim, self._hover, 1)
        super().enterEvent(event)

    def leaveEvent(self, event):
        run(self._hover_anim, self._hover, 0)
        super().leaveEvent(event)

    def sizeHint(self):
        metrics = self.fontMetrics()
        return QSize(metrics.horizontalAdvance(self.text()) + 30,
                     max(32, metrics.height() + 12))

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        p = palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        primary = self.objectName() == "primary"
        if primary:
            fill = mix(p["accent"], p["accent_dark"], self._hover)
            ink = QColor("#ffffff")
        elif self.isChecked():
            fill = QColor(p["accent_soft"])
            ink = QColor(p["accent_text"])
        else:
            fill = mix(p["chip"], p["accent_soft"], self._hover * 0.7)
            ink = mix(p["ink"], p["accent_text"], self._hover)
        fill = mix(fill, p["ink"], self._down * 0.08)
        if not self.isEnabled():
            fill, ink = QColor(p["chip"]), QColor(p["muted"])
        inset = self._down * 1.0
        rect = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
        painter.setPen(Qt.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 9, 9)
        painter.setPen(ink)
        painter.drawText(self.rect(), Qt.AlignCenter, self.text())


class Segmented(QWidget):
    """分段切换，选中底块滑动。"""
    changed = Signal(int)

    def __init__(self, labels, parent=None):
        super().__init__(parent)
        self.labels = list(labels)
        self.index = 0
        self._pos = 0.0
        self._anim = animator(self, 240, self._set_pos)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(34)

    def _set_pos(self, v):
        self._pos = v
        self.update()

    def set_labels(self, labels):
        self.labels = list(labels)
        self.updateGeometry()
        self.update()

    def sizeHint(self):
        widest = max(self.fontMetrics().horizontalAdvance(t)
                     for t in self.labels)
        return QSize((widest + 32) * len(self.labels) + 6, 34)

    def minimumSizeHint(self):
        return self.sizeHint()

    def set_index(self, index: int, emit: bool = False):
        if index != self.index:
            self.index = index
            run(self._anim, self._pos, index)
            if emit:
                self.changed.emit(index)

    def mousePressEvent(self, event):
        width = self.width() / len(self.labels)
        index = int(event.position().x() // width)
        self.set_index(max(0, min(len(self.labels) - 1, index)), emit=True)

    def paintEvent(self, event):
        p = palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(p["chip"]))
        painter.drawRoundedRect(QRectF(self.rect()), 11, 11)
        width = (self.width() - 6) / len(self.labels)
        painter.setBrush(QColor(p["accent"]))
        painter.drawRoundedRect(
            QRectF(3 + self._pos * width, 3, width, self.height() - 6), 8, 8)
        font = QFont(self.font())
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        for i, label in enumerate(self.labels):
            near = max(0.0, 1.0 - abs(self._pos - i))
            painter.setPen(mix(p["muted"], "#ffffff", near))
            painter.drawText(QRectF(3 + i * width, 0, width, self.height()),
                             Qt.AlignCenter, label)


def fade_in(widget, duration=220):
    """淡入一次；结束后移除特效（常驻特效会拖慢绘制）。"""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", effect)
    anim.setDuration(duration)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(EASE)
    anim.finished.connect(lambda: widget.setGraphicsEffect(None))
    anim.start()


class FadeStack(QStackedWidget):
    def setCurrentIndex(self, index):
        if index != self.currentIndex():
            super().setCurrentIndex(index)
            if self.isVisible():
                fade_in(self.currentWidget())


class SmoothScroll(QObject):
    """滚轮滚动加缓动。挂在任意 QAbstractScrollArea 上。"""

    def __init__(self, area):
        super().__init__(area)
        self.bar = area.verticalScrollBar()
        self.target = 0
        if isinstance(area, QAbstractItemView):
            area.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.anim = animator(self, 260,
                             lambda v: self.bar.setValue(int(v)))
        area.viewport().installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel and event.pixelDelta().isNull() \
                and event.angleDelta().y():
            running = self.anim.state() == QVariantAnimation.Running
            base = self.target if running else self.bar.value()
            self.target = max(self.bar.minimum(), min(
                self.bar.maximum(), base - event.angleDelta().y() * 0.9))
            run(self.anim, self.bar.value(), self.target)
            return True
        return False


ROLE_UID = Qt.UserRole
ROLE_BANK = Qt.UserRole + 1
ROLE_ROW = Qt.UserRole + 2     # (patch, 名称, 键位, 是否收藏)


class PresetDelegate(QStyledItemDelegate):
    """预设列表：编号徽标 + 名称 + 键位范围。"""

    def sizeHint(self, option, index):
        return QSize(0, 32 if index.data(ROLE_UID) is None else 40)

    def paint(self, painter, option, index):
        p = palette()
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(option.rect).adjusted(4, 2, -4, -2)
        data = index.data(ROLE_ROW)
        font = QFont(option.font)
        if data is None:    # Bank 分组标题
            font.setWeight(QFont.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor(p["muted"]))
            mark = "▾" if option.state & QStyle.State_Open else "▸"
            painter.drawText(rect.adjusted(8, 0, 0, 0), Qt.AlignVCenter,
                             f"{mark}  {index.data(Qt.DisplayRole)}")
            painter.restore()
            return
        patch, name, keys, starred = data
        selected = bool(option.state & QStyle.State_Selected)
        if selected or option.state & QStyle.State_MouseOver:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(p["accent_soft" if selected else "chip"]))
            painter.drawRoundedRect(rect, 9, 9)
        badge = QRectF(rect.left() + 8, rect.center().y() - 11, 34, 22)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(p["accent" if selected else "chip"]))
        painter.drawRoundedRect(badge, 7, 7)
        painter.setPen(QColor("#ffffff" if selected else p["muted"]))
        painter.drawText(badge, Qt.AlignCenter, f"{patch:03d}")
        painter.setPen(QColor(p["muted"]))
        keys_rect = rect.adjusted(0, 0, -10, 0)
        painter.drawText(keys_rect, Qt.AlignVCenter | Qt.AlignRight, keys)
        text_rect = rect.adjusted(52, 0, -74, 0)
        if starred:
            painter.setPen(QPen(QColor(p["accent"])))
            painter.drawText(rect.adjusted(0, 0, -62, 0),
                             Qt.AlignVCenter | Qt.AlignRight, "★")
        font.setWeight(QFont.DemiBold if selected else QFont.Normal)
        painter.setFont(font)
        painter.setPen(QColor(p["ink"]))
        painter.drawText(text_rect, Qt.AlignVCenter, painter.fontMetrics()
                         .elidedText(name, Qt.ElideRight,
                                     int(text_rect.width())))
        painter.restore()
