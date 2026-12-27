"""主窗口：简洁但精致 —— 暖白底、黄铜色点缀、细边框、统一间距。"""
from __future__ import annotations

import os
import sys
import tempfile

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QSlider,
    QScrollArea, QSpinBox, QSplitter, QStatusBar, QTabWidget, QTableWidget,
    QTableWidgetItem,
    QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .. import __version__
from ..edit import EditSession
from ..export import batch_export, export_file
from ..midi import parse_midi_file
from ..model import GEN_NAMES, GEN_SAMPLE_ID
from ..parser import SoundFont
from ..synth import FluidSynth, render_note, render_notes, render_sample
from ..writer import save_soundfont
from .widgets import PianoRollWidget, PianoWidget, WaveformWidget, note_name

STYLE = """
QMainWindow, QWidget { background: #f7f4ee; color: #26221d;
    font-family: "Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    font-size: 13px; }
QFrame#card { background: #fbf9f5; border: 1px solid #e3ddd2; border-radius: 10px; }
QLabel#title { font-size: 16px; font-weight: 600; }
QLabel#muted { color: #8a8175; }
QLineEdit, QSpinBox, QComboBox { background: #ffffff; border: 1px solid #ddd5c6;
    border-radius: 7px; padding: 5px 9px; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: #b07d2b; }
QPushButton { background: #ffffff; border: 1px solid #ddd5c6; border-radius: 7px;
    padding: 6px 14px; }
QPushButton:hover { border-color: #b07d2b; color: #8a5f1d; }
QPushButton:pressed { background: #f3ecdd; }
QPushButton#primary { background: #b07d2b; border-color: #b07d2b; color: #ffffff; }
QPushButton#primary:hover { background: #9a6c24; color: #ffffff; }
QTableWidget, QTreeWidget, QListWidget { background: #fbf9f5;
    border: 1px solid #e3ddd2; border-radius: 10px; outline: none; }
QTableWidget::item, QTreeWidget::item, QListWidget::item { padding: 4px 6px; }
QTableWidget::item:selected, QTreeWidget::item:selected,
QListWidget::item:selected { background: #e8dcc4; color: #26221d; }
QHeaderView::section { background: #f1ece2; border: none;
    border-bottom: 1px solid #e3ddd2; padding: 6px; color: #6f6657; }
QTabWidget::pane { border: 1px solid #e3ddd2; border-radius: 10px;
    background: #fbf9f5; top: -1px; }
QTabBar::tab { background: transparent; border: none; padding: 7px 16px;
    color: #8a8175; }
QTabBar::tab:selected { color: #26221d; font-weight: 600;
    border-bottom: 2px solid #b07d2b; }
QMenuBar { background: #f7f4ee; border-bottom: 1px solid #e3ddd2; }
QMenuBar::item:selected { background: #e8dcc4; border-radius: 5px; }
QMenu { background: #fbf9f5; border: 1px solid #e3ddd2; border-radius: 8px;
    padding: 4px; }
QMenu::item { padding: 5px 22px; border-radius: 5px; }
QMenu::item:selected { background: #e8dcc4; }
QStatusBar { background: #f7f4ee; color: #8a8175;
    border-top: 1px solid #e3ddd2; }
QSlider::groove:horizontal { height: 4px; background: #e3ddd2; border-radius: 2px; }
QSlider::handle:horizontal { width: 14px; height: 14px; margin: -5px 0;
    background: #b07d2b; border-radius: 7px; }
QSplitter::handle { background: transparent; width: 8px; }
QScrollBar:vertical { background: transparent; width: 9px; }
QScrollBar::handle:vertical { background: #d8cfbc; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""

# 电脑键盘映射：两行
KEY_MAP = {}
for _i, _ch in enumerate("zsxdcvgbhnjm"):
    KEY_MAP[_ch] = 48 + _i          # C3 起下行
for _i, _ch in enumerate("q2w3er5t6y7u"):
    KEY_MAP[_ch] = 60 + _i          # C4 起上行


def _card(layout) -> QFrame:
    frame = QFrame()
    frame.setObjectName("card")
    frame.setLayout(layout)
    return frame


class MainWindow(QMainWindow):
    def __init__(self, initial_path: str = None):
        super().__init__()
        self.setWindowTitle("SF2 读取器")
        self.resize(1180, 760)
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLE)

        self.sf: SoundFont = None
        self.session: EditSession = None
        self.current_preset = None
        self.velocity = 100
        self.fluid = FluidSynth()
        self._temp_files = []
        self._roll_timer = QTimer(self)
        self._roll_timer.timeout.connect(self._play_roll_once)
        self._midi_in = None

        self.player = QMediaPlayer(self)
        self.audio_out = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_out)

        self._build_menu()
        self._build_ui()
        self.setStatusBar(QStatusBar())
        self._update_status("把 .sf2 文件拖进来，或用「文件 → 打开」")
        if initial_path:
            self.open_file(initial_path)

    # ---------- 界面 ----------
    def _build_menu(self):
        menu_file = self.menuBar().addMenu("文件")
        for text, shortcut, slot in (
                ("打开…", QKeySequence.Open, self._choose_open),
                ("另存为…", QKeySequence.SaveAs, self._save_as),
                ("保存（覆盖前自动备份）", QKeySequence.Save, self._save_overwrite),
                (None, None, None),
                ("导出预设列表…", None, self._export_list),
                ("批量导出文件夹…", None, self._batch_export),
                (None, None, None),
                ("退出", QKeySequence.Quit, self.close)):
            if text is None:
                menu_file.addSeparator()
                continue
            action = QAction(text, self)
            if shortcut:
                action.setShortcut(shortcut)
            action.triggered.connect(slot)
            menu_file.addAction(action)

        menu_edit = self.menuBar().addMenu("编辑")
        self.action_undo = QAction("撤销", self)
        self.action_undo.setShortcut(QKeySequence.Undo)
        self.action_undo.triggered.connect(self._undo)
        self.action_redo = QAction("重做", self)
        self.action_redo.setShortcut(QKeySequence.Redo)
        self.action_redo.triggered.connect(self._redo)
        menu_edit.addActions([self.action_undo, self.action_redo])

        menu_tools = self.menuBar().addMenu("工具")
        action_assoc = QAction("关联 .sf2 文件（双击打开）", self)
        action_assoc.triggered.connect(self._associate)
        action_midi = QAction("连接 MIDI 键盘", self)
        action_midi.triggered.connect(self._connect_midi_keyboard)
        menu_tools.addActions([action_assoc, action_midi])

        menu_help = self.menuBar().addMenu("帮助")
        action_about = QAction("关于", self)
        action_about.triggered.connect(self._about)
        menu_help.addAction(action_about)

    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 12, 14, 10)
        root.setSpacing(10)

        header = QHBoxLayout()
        self.file_label = QLabel("未打开文件")
        self.file_label.setObjectName("title")
        self.info_label = QLabel("")
        self.info_label.setObjectName("muted")
        header.addWidget(self.file_label)
        header.addWidget(self.info_label, 1)
        open_btn = QPushButton("打开 SF2")
        open_btn.setObjectName("primary")
        open_btn.clicked.connect(self._choose_open)
        header.addWidget(open_btn)
        root.addLayout(header)

        splitter = QSplitter(Qt.Horizontal)

        # 左：预设列表
        left_layout = QVBoxLayout()
        left_layout.setContentsMargins(10, 10, 10, 10)
        left_layout.setSpacing(8)
        search_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索预设名称…")
        self.search_edit.textChanged.connect(self._refresh_preset_table)
        self.sort_combo = QComboBox()
        self.sort_combo.addItems(["按 Bank/Patch", "按名称", "按键位范围"])
        self.sort_combo.currentIndexChanged.connect(self._refresh_preset_table)
        search_row.addWidget(self.search_edit, 1)
        search_row.addWidget(self.sort_combo)
        left_layout.addLayout(search_row)

        self.preset_table = QTableWidget(0, 4)
        self.preset_table.setHorizontalHeaderLabels(["Bank", "Patch", "名称", "键位"])
        self.preset_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.preset_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.preset_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.preset_table.verticalHeader().hide()
        header_view = self.preset_table.horizontalHeader()
        header_view.setSectionResizeMode(2, QHeaderView.Stretch)
        for col in (0, 1, 3):
            header_view.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.preset_table.itemSelectionChanged.connect(self._on_preset_selected)
        self.preset_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.preset_table.customContextMenuRequested.connect(self._preset_context_menu)
        left_layout.addWidget(self.preset_table, 1)

        preset_btns = QHBoxLayout()
        for text, slot in (("新建", self._new_preset), ("复制", self._copy_preset),
                           ("改名/Bank", self._edit_preset), ("删除", self._delete_preset)):
            btn = QPushButton(text)
            btn.clicked.connect(slot)
            preset_btns.addWidget(btn)
        left_layout.addLayout(preset_btns)
        splitter.addWidget(_card(left_layout))

        # 右：标签页
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_detail_tab(), "详情")
        self.tabs.addTab(self._build_sample_tab(), "采样")
        self.tabs.addTab(self._build_roll_tab(), "钢琴卷帘")
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        root.addWidget(splitter, 1)

        # 底部：键盘试音
        bottom_layout = QVBoxLayout()
        bottom_layout.setContentsMargins(10, 8, 10, 10)
        bottom_layout.setSpacing(6)
        vel_row = QHBoxLayout()
        vel_label = QLabel("力度")
        vel_label.setObjectName("muted")
        self.vel_slider = QSlider(Qt.Horizontal)
        self.vel_slider.setRange(1, 127)
        self.vel_slider.setValue(100)
        self.vel_slider.setFixedWidth(180)
        self.vel_value = QLabel("100")
        self.vel_slider.valueChanged.connect(
            lambda v: (setattr(self, "velocity", v), self.vel_value.setText(str(v))))
        hint = QLabel("鼠标点键盘，或用电脑键盘 Z 行 / Q 行弹奏")
        hint.setObjectName("muted")
        vel_row.addWidget(vel_label)
        vel_row.addWidget(self.vel_slider)
        vel_row.addWidget(self.vel_value)
        vel_row.addStretch(1)
        vel_row.addWidget(hint)
        bottom_layout.addLayout(vel_row)
        self.piano = PianoWidget()
        self.piano.note_on.connect(self._note_on)
        self.piano.note_off.connect(self._note_off)
        bottom_layout.addWidget(self.piano)
        root.addWidget(_card(bottom_layout))

        self.setCentralWidget(central)

    def _build_detail_tab(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        self.detail_tree = QTreeWidget()
        self.detail_tree.setHeaderLabels(["项目", "值"])
        self.detail_tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        layout.addWidget(self.detail_tree, 1)
        zone_btns = QHBoxLayout()
        edit_zone_btn = QPushButton("编辑选中乐器区域…")
        edit_zone_btn.clicked.connect(self._edit_zone)
        zone_btns.addWidget(edit_zone_btn)
        zone_btns.addStretch(1)
        layout.addLayout(zone_btns)
        page = QWidget()
        page.setLayout(layout)
        return page

    def _build_sample_tab(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        self.sample_list = QListWidget()
        self.sample_list.currentRowChanged.connect(self._on_sample_selected)
        layout.addWidget(self.sample_list, 1)
        self.waveform = WaveformWidget()
        layout.addWidget(self.waveform)
        btns = QHBoxLayout()
        play_btn = QPushButton("播放采样")
        play_btn.clicked.connect(self._play_sample)
        edit_btn = QPushButton("编辑采样…")
        edit_btn.clicked.connect(self._edit_sample)
        btns.addWidget(play_btn)
        btns.addWidget(edit_btn)
        btns.addStretch(1)
        layout.addLayout(btns)
        page = QWidget()
        page.setLayout(layout)
        return page

    def _build_roll_tab(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        controls = QHBoxLayout()
        self.roll_play_btn = QPushButton("▶ 循环播放")
        self.roll_play_btn.setObjectName("primary")
        self.roll_play_btn.clicked.connect(self._toggle_roll)
        import_btn = QPushButton("导入 MIDI…")
        import_btn.clicked.connect(self._import_midi)
        clear_btn = QPushButton("清空")
        clear_btn.clicked.connect(self._clear_roll)
        bpm_label = QLabel("BPM")
        bpm_label.setObjectName("muted")
        self.bpm_spin = QSpinBox()
        self.bpm_spin.setRange(30, 300)
        self.bpm_spin.setValue(120)
        self.bpm_spin.valueChanged.connect(
            lambda v: setattr(self.roll, "bpm", float(v)))
        loop_label = QLabel("循环(拍)")
        loop_label.setObjectName("muted")
        self.loop_spin = QSpinBox()
        self.loop_spin.setRange(1, 64)
        self.loop_spin.setValue(8)
        self.loop_spin.valueChanged.connect(
            lambda v: (setattr(self.roll, "loop_beats", float(v)), self.roll.update()))
        hint = QLabel("点击画音符 · 拖动移动 · 拖右边缘改长短 · 滚轮改力度 · 右键删除")
        hint.setObjectName("muted")
        controls.addWidget(self.roll_play_btn)
        controls.addWidget(import_btn)
        controls.addWidget(clear_btn)
        controls.addWidget(bpm_label)
        controls.addWidget(self.bpm_spin)
        controls.addWidget(loop_label)
        controls.addWidget(self.loop_spin)
        controls.addStretch(1)
        layout.addLayout(controls)
        layout.addWidget(hint)
        self.roll = PianoRollWidget()
        self.roll.note_preview.connect(lambda k, v: self._note_on(k, v))
        scroll = QScrollArea()
        scroll.setWidget(self.roll)
        scroll.setWidgetResizable(True)
        layout.addWidget(scroll, 1)
        # 默认滚到中央 C 附近
        QTimer.singleShot(0, lambda: scroll.verticalScrollBar().setValue(
            int((PianoRollWidget.HIGH - 72) * PianoRollWidget.ROW_H)))
        page = QWidget()
        page.setLayout(layout)
        return page

    # ---------- 状态 ----------
    def _update_status(self, text):
        self.statusBar().showMessage(text)

    def _refresh_title(self):
        dirty = " *" if self.session and self.session.dirty else ""
        name = os.path.basename(self.sf.path) if self.sf else ""
        self.setWindowTitle(f"SF2 读取器 — {name}{dirty}" if name else "SF2 读取器")
        self.action_undo.setEnabled(bool(self.session and self.session.can_undo))
        self.action_redo.setEnabled(bool(self.session and self.session.can_redo))

    # ---------- 打开 ----------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(".sf2"):
                self.open_file(path)
                break

    def _choose_open(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "打开 SF2", "", "SoundFont (*.sf2);;所有文件 (*)")
        if path:
            self.open_file(path)

    def open_file(self, path: str):
        try:
            sf = SoundFont(path)
        except Exception as exc:
            QMessageBox.warning(self, "打开失败", f"无法打开文件：\n{exc}")
            return
        if self.sf:
            self.sf.close()
        self.sf = sf
        self.session = EditSession(sf)
        self.current_preset = None
        self.file_label.setText(os.path.basename(path))
        size_mb = sf.file_size / 1024 / 1024
        self.info_label.setText(
            f"{size_mb:.1f} MB · 预设 {len(sf.presets)} · 乐器 {len(sf.instruments)}"
            f" · 采样 {len(sf.samples)}"
            + (f" · {sf.info.get('INAM', '')}" if sf.info.get("INAM") else ""))
        if self.fluid.available:
            self.fluid.load(path)
        self._refresh_preset_table()
        self._refresh_sample_list()
        self._refresh_title()
        if sf.warnings:
            self._update_status("已打开（有警告）：" + "；".join(sf.warnings[:3]))
        else:
            self._update_status(f"已打开 {os.path.basename(path)}")

    # ---------- 预设列表 ----------
    def _visible_presets(self):
        if not self.sf:
            return []
        presets = list(self.sf.presets)
        keyword = self.search_edit.text().strip().lower()
        if keyword:
            presets = [p for p in presets if keyword in p.name.lower()]
        mode = self.sort_combo.currentIndex()
        if mode == 0:
            presets.sort(key=lambda p: (p.bank, p.patch))
        elif mode == 1:
            presets.sort(key=lambda p: p.name.lower())
        else:
            presets.sort(key=lambda p: self.sf.preset_key_range(p))
        return presets

    def _refresh_preset_table(self):
        presets = self._visible_presets()
        self.preset_table.setRowCount(len(presets))
        for row, p in enumerate(presets):
            lo, hi = self.sf.preset_key_range(p)
            values = [str(p.bank), str(p.patch), p.name, f"{lo}–{hi}"]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.UserRole, id(p))
                if col != 2:
                    item.setTextAlignment(Qt.AlignCenter)
                self.preset_table.setItem(row, col, item)
        self._visible = presets

    def _selected_preset(self):
        row = self.preset_table.currentRow()
        if row < 0 or not hasattr(self, "_visible") or row >= len(self._visible):
            return self.current_preset
        return self._visible[row]

    def _on_preset_selected(self):
        preset = self._selected_preset()
        if preset is None or not self.sf:
            return
        self.current_preset = preset
        lo, hi = self.sf.preset_key_range(preset)
        self.piano.set_sounding_range(lo, hi)
        if self.fluid.available:
            self.fluid.program_select(preset.bank, preset.patch)
        self._refresh_detail()
        self._update_status(
            f"{preset.name}（Bank {preset.bank} / Patch {preset.patch}，键位 {lo}–{hi}）")

    def _refresh_detail(self):
        self.detail_tree.clear()
        if not self.sf or not self.current_preset:
            return
        preset = self.current_preset
        root = QTreeWidgetItem([f"预设 {preset.name}",
                                f"Bank {preset.bank} · Patch {preset.patch}"])
        self.detail_tree.addTopLevelItem(root)
        for zi, zone in enumerate(preset.zones):
            zitem = QTreeWidgetItem([f"预设区域 {zi + 1}", ""])
            root.addChild(zitem)
            for g in zone.generators:
                zitem.addChild(QTreeWidgetItem([g.describe(), ""]))
            for idx in [zone.gen(41).amount] if zone.gen(41) else []:
                if not (0 <= idx < len(self.sf.instruments)):
                    continue
                instrument = self.sf.instruments[idx]
                iitem = QTreeWidgetItem([f"乐器 {instrument.name}", f"#{idx}"])
                zitem.addChild(iitem)
                for izi, izone in enumerate(instrument.zones):
                    iz_item = QTreeWidgetItem([f"乐器区域 {izi + 1}", ""])
                    iz_item.setData(0, Qt.UserRole, (idx, izi))
                    iitem.addChild(iz_item)
                    for g in izone.generators:
                        text = g.describe()
                        if g.oper == GEN_SAMPLE_ID and 0 <= g.amount < len(self.sf.samples):
                            text += f"（{self.sf.samples[g.amount].name}）"
                        iz_item.addChild(QTreeWidgetItem([text, ""]))
        self.detail_tree.expandToDepth(2)
        if self.sf.info:
            info_item = QTreeWidgetItem(["文件信息", ""])
            self.detail_tree.addTopLevelItem(info_item)
            for key, value in self.sf.info.items():
                if len(str(value)) < 200:
                    info_item.addChild(QTreeWidgetItem([key, str(value)]))

    # ---------- 采样页 ----------
    def _refresh_sample_list(self):
        self.sample_list.clear()
        if not self.sf:
            return
        for i, sh in enumerate(self.sf.samples):
            self.sample_list.addItem(QListWidgetItem(
                f"{i:4d}  {sh.name}  ·  {sh.length} 点 · {sh.sample_rate} Hz"
                f" · 根音 {note_name(sh.original_pitch) if sh.original_pitch < 128 else '—'}"))

    def _on_sample_selected(self, row):
        if not self.sf or row < 0 or row >= len(self.sf.samples):
            return
        sh = self.sf.samples[row]
        try:
            data = self.sf.read_sample(row)
        except Exception as exc:
            self._update_status(f"采样读取失败：{exc}")
            return
        loop = None
        if sh.end_loop > sh.start_loop:
            loop = (sh.start_loop - sh.start, sh.end_loop - sh.start)
        self.waveform.set_sample(
            data, loop, f"{sh.name} · {len(data)} 点 · {sh.sample_rate} Hz")

    def _play_sample(self):
        row = self.sample_list.currentRow()
        if not self.sf or row < 0:
            return
        self._play_wav(render_sample(self.sf, row))

    # ---------- 试音 ----------
    def _play_wav(self, wav_bytes: bytes):
        fd, path = tempfile.mkstemp(prefix="sf2reader-", suffix=".wav")
        with os.fdopen(fd, "wb") as fh:
            fh.write(wav_bytes)
        self._temp_files.append(path)
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.play()

    def _note_on(self, key: int, vel: int = None):
        if not self.sf or not self.current_preset:
            self._update_status("先打开 SF2 并选中一个预设")
            return
        vel = self.velocity if vel is None else vel
        if self.fluid.available:
            self.fluid.note_on(key, vel)
        else:
            self._play_wav(render_note(self.sf, self.current_preset, key, vel,
                                       duration=2.5, release_at=1.8))

    def _note_off(self, key: int):
        if self.fluid.available:
            self.fluid.note_off(key)

    def keyPressEvent(self, event):
        if event.isAutoRepeat() or isinstance(self.focusWidget(), QLineEdit):
            return super().keyPressEvent(event)
        key = KEY_MAP.get(event.text().lower())
        if key is not None:
            self.piano.press(key)
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.isAutoRepeat():
            return super().keyReleaseEvent(event)
        key = KEY_MAP.get(event.text().lower())
        if key is not None:
            self.piano.release(key)
            return
        super().keyReleaseEvent(event)

    # ---------- 钢琴卷帘 ----------
    def _toggle_roll(self):
        if self._roll_timer.isActive():
            self._roll_timer.stop()
            self.player.stop()
            self.roll_play_btn.setText("▶ 循环播放")
            return
        if not self.sf or not self.current_preset:
            self._update_status("先打开 SF2 并选中一个预设")
            return
        self._play_roll_once()
        loop_sec = self.roll.loop_beats * 60.0 / self.roll.bpm
        self._roll_timer.start(int(loop_sec * 1000))
        self.roll_play_btn.setText("■ 停止")

    def _play_roll_once(self):
        if not self.sf or not self.current_preset:
            return
        notes = [n for n in self.roll.notes_seconds()
                 if n[0] < self.roll.loop_beats * 60.0 / self.roll.bpm]
        self._play_wav(render_notes(self.sf, self.current_preset, notes, tail=0.3))

    def _import_midi(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "导入 MIDI", "", "MIDI 文件 (*.mid *.midi)")
        if not path:
            return
        try:
            result = parse_midi_file(path)
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        self.roll.set_notes_seconds(result["notes"], result["bpm"])
        self.bpm_spin.setValue(int(result["bpm"]))
        self.loop_spin.setValue(int(self.roll.loop_beats))
        self._update_status(f"已导入 {len(result['notes'])} 个音符")

    def _clear_roll(self):
        self.roll.notes = []
        self.roll.selected = None
        self.roll.update()

    # ---------- 编辑 ----------
    def _after_edit(self):
        self._refresh_preset_table()
        self._refresh_sample_list()
        self._refresh_detail()
        self._refresh_title()

    def _undo(self):
        if self.session and self.session.undo():
            self._after_edit()
            self._update_status("已撤销")

    def _redo(self):
        if self.session and self.session.redo():
            self._after_edit()
            self._update_status("已重做")

    def _preset_context_menu(self, pos):
        menu = QMenu(self)
        for text, slot in (("改名 / Bank / Patch…", self._edit_preset),
                           ("复制预设", self._copy_preset),
                           ("删除预设", self._delete_preset)):
            action = QAction(text, self)
            action.triggered.connect(slot)
            menu.addAction(action)
        menu.exec(self.preset_table.viewport().mapToGlobal(pos))

    def _edit_preset(self):
        preset = self._selected_preset()
        if not preset:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("编辑预设")
        form = QFormLayout(dialog)
        name_edit = QLineEdit(preset.name)
        bank_spin = QSpinBox()
        bank_spin.setRange(0, 65535)
        bank_spin.setValue(preset.bank)
        patch_spin = QSpinBox()
        patch_spin.setRange(0, 65535)
        patch_spin.setValue(preset.patch)
        form.addRow("名称", name_edit)
        form.addRow("Bank", bank_spin)
        form.addRow("Patch", patch_spin)
        btns = QHBoxLayout()
        ok_btn = QPushButton("确定")
        ok_btn.setObjectName("primary")
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(dialog.reject)
        btns.addStretch(1)
        btns.addWidget(cancel_btn)
        btns.addWidget(ok_btn)
        form.addRow(btns)
        if dialog.exec() != QDialog.Accepted:
            return
        if name_edit.text() != preset.name:
            self.session.rename_preset(preset, name_edit.text())
        dup = self.session.set_preset_bank_patch(
            preset, bank_spin.value(), patch_spin.value())
        if dup is not None:
            QMessageBox.warning(
                self, "Bank/Patch 重复",
                f"Bank {bank_spin.value()} / Patch {patch_spin.value()} "
                f"已存在预设「{dup.name}」，两者会冲突。")
        self._after_edit()

    def _copy_preset(self):
        preset = self._selected_preset()
        if preset:
            self.session.copy_preset(preset)
            self._after_edit()

    def _delete_preset(self):
        preset = self._selected_preset()
        if not preset:
            return
        if QMessageBox.question(self, "删除预设",
                                f"确定删除预设「{preset.name}」？") != QMessageBox.Yes:
            return
        self.session.delete_preset(preset)
        self.current_preset = None
        self._after_edit()

    def _new_preset(self):
        if not self.sf:
            return
        name, ok = QInputDialog.getText(self, "新建预设", "名称：", text="新预设")
        if ok:
            self.session.new_preset(name=name)
            self._after_edit()

    def _edit_zone(self):
        item = self.detail_tree.currentItem()
        data = item.data(0, Qt.UserRole) if item else None
        if not data:
            QMessageBox.information(self, "编辑区域",
                                    "先在详情树里选中一个「乐器区域」。")
            return
        inst_idx, zone_idx = data
        zone = self.sf.instruments[inst_idx].zones[zone_idx]
        from ..model import (GEN_ATTACK_VOL_ENV, GEN_DECAY_VOL_ENV,
                             GEN_FINE_TUNE, GEN_INITIAL_ATTENUATION,
                             GEN_OVERRIDING_ROOT_KEY, GEN_PAN,
                             GEN_RELEASE_VOL_ENV, GEN_SUSTAIN_VOL_ENV)
        dialog = QDialog(self)
        dialog.setWindowTitle("编辑乐器区域")
        form = QFormLayout(dialog)

        def spin(lo, hi, value):
            s = QSpinBox()
            s.setRange(lo, hi)
            s.setValue(value)
            return s

        klo, khi = zone.key_range
        vlo, vhi = zone.vel_range
        fields = {
            "key_lo": spin(0, 127, klo), "key_hi": spin(0, 127, khi),
            "vel_lo": spin(0, 127, vlo), "vel_hi": spin(0, 127, vhi),
            "root": spin(-1, 127, zone.gen_amount(GEN_OVERRIDING_ROOT_KEY, -1)),
            "fine": spin(-99, 99, zone.gen_amount(GEN_FINE_TUNE, 0)),
            "atten": spin(0, 1440, zone.gen_amount(GEN_INITIAL_ATTENUATION, 0)),
            "pan": spin(-500, 500, zone.gen_amount(GEN_PAN, 0)),
            "attack": spin(-12000, 8000, zone.gen_amount(GEN_ATTACK_VOL_ENV, -12000)),
            "decay": spin(-12000, 8000, zone.gen_amount(GEN_DECAY_VOL_ENV, -12000)),
            "sustain": spin(0, 1440, zone.gen_amount(GEN_SUSTAIN_VOL_ENV, 0)),
            "release": spin(-12000, 8000, zone.gen_amount(GEN_RELEASE_VOL_ENV, -12000)),
        }
        labels = {"key_lo": "键位下限", "key_hi": "键位上限",
                  "vel_lo": "力度下限", "vel_hi": "力度上限",
                  "root": "根音覆盖（-1=用采样原始音高）",
                  "fine": "微调（音分）", "atten": "衰减（centibel，0最响）",
                  "pan": "声像（-500左…500右）",
                  "attack": "包络起音（timecents）", "decay": "包络衰减（timecents）",
                  "sustain": "包络延音衰减（centibel）",
                  "release": "包络释音（timecents）"}
        for key, label in labels.items():
            form.addRow(label, fields[key])
        btns = QHBoxLayout()
        ok_btn = QPushButton("确定")
        ok_btn.setObjectName("primary")
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(dialog.reject)
        btns.addStretch(1)
        btns.addWidget(cancel_btn)
        btns.addWidget(ok_btn)
        form.addRow(btns)
        if dialog.exec() != QDialog.Accepted:
            return
        v = {k: s.value() for k, s in fields.items()}
        self.session.set_zone_key_range(zone, v["key_lo"], v["key_hi"])
        self.session.set_zone_vel_range(zone, v["vel_lo"], v["vel_hi"])
        self.session.set_zone_root_key(zone, None if v["root"] < 0 else v["root"])
        self.session.set_zone_fine_tune(zone, v["fine"])
        self.session.set_zone_volume(zone, v["atten"])
        self.session.set_zone_pan(zone, v["pan"])
        self.session.set_zone_envelope(
            zone, attack=v["attack"], decay=v["decay"],
            sustain=v["sustain"], release=v["release"])
        self._after_edit()

    def _edit_sample(self):
        row = self.sample_list.currentRow()
        if not self.sf or row < 0:
            return
        sh = self.sf.samples[row]
        dialog = QDialog(self)
        dialog.setWindowTitle("编辑采样")
        form = QFormLayout(dialog)
        name_edit = QLineEdit(sh.name)
        loop_start = QSpinBox()
        loop_start.setRange(sh.start, sh.end)
        loop_start.setValue(sh.start_loop)
        loop_end = QSpinBox()
        loop_end.setRange(sh.start, sh.end)
        loop_end.setValue(sh.end_loop)
        pitch_spin = QSpinBox()
        pitch_spin.setRange(0, 127)
        pitch_spin.setValue(min(127, sh.original_pitch))
        corr_spin = QSpinBox()
        corr_spin.setRange(-99, 99)
        corr_spin.setValue(sh.pitch_correction)
        form.addRow("名称", name_edit)
        form.addRow("循环起点", loop_start)
        form.addRow("循环终点", loop_end)
        form.addRow("原始音高", pitch_spin)
        form.addRow("音高修正（音分）", corr_spin)
        btns = QHBoxLayout()
        ok_btn = QPushButton("确定")
        ok_btn.setObjectName("primary")
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(dialog.reject)
        btns.addStretch(1)
        btns.addWidget(cancel_btn)
        btns.addWidget(ok_btn)
        form.addRow(btns)
        if dialog.exec() != QDialog.Accepted:
            return
        self.session.rename_sample(row, name_edit.text())
        self.session.set_sample_loop(row, loop_start.value(), loop_end.value())
        self.session.set_sample_original_pitch(row, pitch_spin.value(),
                                               corr_spin.value())
        self._after_edit()
        self._on_sample_selected(row)

    # ---------- 保存 / 导出 ----------
    def _save_as(self):
        if not self.sf:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "另存为", "", "SoundFont (*.sf2)")
        if not path:
            return
        if not path.lower().endswith(".sf2"):
            path += ".sf2"
        try:
            save_soundfont(self.sf, path, backup=False)
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", str(exc))
            return
        self.session.mark_saved()
        self._refresh_title()
        self._update_status(f"已另存为 {path}")

    def _save_overwrite(self):
        if not self.sf:
            return
        if QMessageBox.question(
                self, "覆盖原文件",
                f"覆盖 {os.path.basename(self.sf.path)}？\n"
                "覆盖前会自动备份为 .bak。") != QMessageBox.Yes:
            return
        try:
            save_soundfont(self.sf, self.sf.path, backup=True)
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", str(exc))
            return
        self.session.mark_saved()
        self._refresh_title()
        self._update_status("已保存，原文件备份为 .bak")

    def _export_list(self):
        if not self.sf:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "导出预设列表", "", "CSV (*.csv);;TXT (*.txt);;JSON (*.json)")
        if not path:
            return
        try:
            export_file(self.sf, path)
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", str(exc))
            return
        self._update_status(f"已导出到 {path}")

    def _batch_export(self):
        input_dir = QFileDialog.getExistingDirectory(self, "选择 SF2 文件夹（含子文件夹）")
        if not input_dir:
            return
        output_dir = QFileDialog.getExistingDirectory(self, "选择导出目标文件夹")
        if not output_dir:
            return
        fmt, ok = QInputDialog.getItem(self, "导出格式", "格式：",
                                       ["csv", "txt", "json"], 0, False)
        if not ok:
            return
        result = batch_export(input_dir, output_dir, fmt, recursive=True)
        QMessageBox.information(
            self, "批量导出完成",
            f"成功 {len(result['ok'])} 个，失败 {len(result['failed'])} 个。\n"
            f"汇总表：{result['summary']}")

    # ---------- 工具 ----------
    def _associate(self):
        if sys.platform != "win32":
            QMessageBox.information(self, "文件关联",
                                    "文件关联仅支持 Windows。")
            return
        import winreg
        exe = sys.executable
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                                  r"Software\Classes\.sf2") as key:
                winreg.SetValueEx(key, None, 0, winreg.REG_SZ, "SF2Reader.File")
            with winreg.CreateKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Classes\SF2Reader.File\shell\open\command") as key:
                winreg.SetValueEx(key, None, 0, winreg.REG_SZ,
                                  f'"{exe}" "%1"')
            QMessageBox.information(self, "文件关联",
                                    "已关联 .sf2，双击即可用 SF2 读取器打开。")
        except OSError as exc:
            QMessageBox.warning(self, "关联失败", str(exc))

    def _connect_midi_keyboard(self):
        try:
            import mido
        except ImportError:
            QMessageBox.information(
                self, "MIDI 键盘",
                "未安装 mido / python-rtmidi，外接 MIDI 键盘不可用。\n"
                "可运行 pip install mido python-rtmidi 后重试。")
            return
        names = mido.get_input_names()
        if not names:
            QMessageBox.information(self, "MIDI 键盘", "没有检测到 MIDI 输入设备。")
            return
        name, ok = QInputDialog.getItem(self, "选择 MIDI 设备", "设备：",
                                        names, 0, False)
        if not ok:
            return
        if self._midi_in:
            self._midi_in.close()

        def callback(msg):
            if msg.type == "note_on" and msg.velocity > 0:
                self.piano.press(msg.note)
                self._note_on(msg.note, msg.velocity)
            elif msg.type in ("note_off",) or (
                    msg.type == "note_on" and msg.velocity == 0):
                self.piano.release(msg.note)
                self._note_off(msg.note)

        self._midi_in = mido.open_input(name, callback=callback)
        self._update_status(f"MIDI 键盘已连接：{name}")

    def _about(self):
        fluid_state = "已检测到，使用 FluidSynth 发声" if self.fluid.available \
            else "未检测到，使用内置纯 Python 合成发声"
        dialog = QDialog(self)
        dialog.setWindowTitle("关于 SF2 读取器")
        dialog.resize(460, 420)
        layout = QVBoxLayout(dialog)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setHtml(f"""
        <h2>SF2 读取器 {__version__}</h2>
        <p>打开、查看、试音、导出与编辑 SoundFont (.sf2) 文件。
        不随软件附带任何音色库。</p>
        <p>发声引擎：{fluid_state}。</p>
        <h3>组件与许可证</h3>
        <ul>
          <li><b>本软件</b> — MIT License</li>
          <li><b>Python</b> — PSF License</li>
          <li><b>PySide6 / Qt</b> — LGPL v3（动态链接，未修改 Qt 本身）</li>
          <li><b>FluidSynth</b>（可选，系统自备）— LGPL v2.1+</li>
          <li><b>mido / python-rtmidi</b>（可选）— MIT</li>
        </ul>
        <p>PySide6 与 FluidSynth 为 LGPL 组件：本软件以动态链接方式使用，
        不修改其源码；分发时保留其许可证文本，用户可自行替换这些库文件。</p>
        """)
        layout.addWidget(browser)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(dialog.accept)
        layout.addWidget(close_btn)
        dialog.exec()

    def closeEvent(self, event):
        if self.session and self.session.dirty:
            answer = QMessageBox.question(
                self, "未保存的修改", "有未保存的修改，确定退出？",
                QMessageBox.Yes | QMessageBox.No)
            if answer != QMessageBox.Yes:
                event.ignore()
                return
        self._roll_timer.stop()
        if self._midi_in:
            self._midi_in.close()
        self.fluid.close()
        if self.sf:
            self.sf.close()
        for path in self._temp_files:
            try:
                os.unlink(path)
            except OSError:
                pass
        super().closeEvent(event)
