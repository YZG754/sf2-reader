"""后台任务：打开/保存/批量导出在 QThread 里跑，UI 不卡。

用法（主窗口）：
    result, error = run_background(self, title, fn, cancellable=True)
fn(progress, cancel) 在工作线程执行：
- progress(fraction 0..1, label="") 报告进度（确定性进度条）
- cancel() 返回用户是否点了取消；fn 应在安全点检查并抛 InterruptedError
对话框模态显示（事件循环照常转，界面可重绘、可点取消），
任务很快完成时不闪对话框（minimumDuration）。
"""
from __future__ import annotations

import threading
import time

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QProgressDialog

from ..i18n import tr


class _Worker(QThread):
    progress = Signal(float, str)
    succeeded = Signal(object)
    failed = Signal(object)       # Exception

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn
        self._cancel_event = threading.Event()

    def request_cancel(self):
        self._cancel_event.set()

    def cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def run(self):
        try:
            result = self._fn(
                lambda frac, label="": self.progress.emit(frac, label),
                self.cancelled)
        except BaseException as exc:    # 含 InterruptedError（用户取消）
            self.failed.emit(exc)
            return
        self.succeeded.emit(result)


def run_background(parent, title: str, fn, cancellable: bool = True):
    """在后台线程跑 fn(progress, cancel)，模态进度对话框。
    返回 (result, None) 成功；(None, exception) 失败/取消
    （取消时 exception 为 InterruptedError）。"""
    dialog = QProgressDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setLabelText(title)
    dialog.setRange(0, 1000)
    dialog.setValue(0)
    dialog.setMinimumDuration(250)      # 快任务不闪框
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)
    if not cancellable:
        dialog.setCancelButton(None)

    worker = _Worker(fn, parent)
    outcome = {}

    last_update = [0.0]

    def on_progress(frac, label):
        now = time.monotonic()
        if frac < 1.0 and now - last_update[0] < 0.05:
            return          # 高频进度信号节流，别把 UI 刷卡
        last_update[0] = now
        dialog.setValue(int(max(0.0, min(1.0, frac)) * 1000))
        if label:
            dialog.setLabelText(label)

    def on_done(result):
        outcome["result"] = result
        dialog.accept()

    def on_failed(exc):
        outcome["error"] = exc
        dialog.accept()

    def on_cancel():
        worker.request_cancel()
        dialog.setLabelText(tr("task_cancelling"))
        dialog.setCancelButton(None)    # 只点一次，等线程安全退出

    worker.progress.connect(on_progress)
    worker.succeeded.connect(on_done)
    worker.failed.connect(on_failed)
    dialog.canceled.connect(on_cancel)
    worker.start()
    dialog.exec()
    worker.wait()
    if "error" in outcome:
        return None, outcome["error"]
    return outcome.get("result"), None
