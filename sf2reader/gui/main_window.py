"""主窗口：简洁但精致 —— 暖白底、黄铜色点缀、细边框、统一间距。"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile

from PySide6.QtCore import (QLocale, QObject, QRunnable, QSettings, Qt,
                            QThreadPool, QTimer, QUrl, Signal)
from PySide6.QtGui import (QAction, QActionGroup, QBrush, QColor, QFont,
                           QGuiApplication, QIcon, QKeySequence)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDockWidget,
    QFileDialog, QFormLayout, QFrame, QHBoxLayout, QHeaderView,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QPushButton, QSlider, QScrollArea,
    QSpinBox, QSplitter, QStatusBar, QTabWidget, QTextBrowser, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .. import __version__
from ..i18n import LANGUAGES, detect_language, set_language, tr
from ..edit import EditSession
from ..export import batch_export, export_file
from ..midi import parse_midi_file, write_midi_file
from ..model import GEN_NAMES, GEN_SAMPLE_ID
from ..parser import SoundFont
from ..synth import (FluidSynth, note_cache, render_note, render_notes,
                     render_sample)
from ..wav_io import (export_sample_wav, export_samples_batch, parse_wav,
                      sample_filename)
from ..writer import save_soundfont
from .theme import build_style, palette, set_theme
from .widgets import PianoRollWidget, PianoWidget, WaveformWidget, note_name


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


class _RenderSignals(QObject):
    done = Signal(bytes, int)   # wav, key (-1 = 非键盘音)


class _RenderTask(QRunnable):
    """后台渲染试音 WAV，不阻塞 UI 线程。"""

    def __init__(self, fn, key=-1):
        super().__init__()
        self.fn = fn
        self.key = key
        self.signals = _RenderSignals()

    def run(self):
        try:
            wav = self.fn()
        except Exception:
            wav = b""
        if wav:
            self.signals.done.emit(wav, self.key)


class MainWindow(QMainWindow):
    def __init__(self, initial_path: str = None):
        super().__init__()
        self.settings = QSettings("YZG754", "SF2Reader")
        saved = self.settings.value("language", "")
        self.language = set_language(
            saved if saved in LANGUAGES
            else detect_language(QLocale.system().name()))
        self.setWindowTitle(tr("app_name"))
        icon_path = self._icon_path()
        if icon_path:
            self.setWindowIcon(QIcon(icon_path))
        self.resize(1180, 760)
        self.setAcceptDrops(True)
        self.theme_mode = self.settings.value("theme", "system")
        if self.theme_mode not in ("system", "light", "dark"):
            self.theme_mode = "system"
        self._apply_theme()
        try:
            QGuiApplication.styleHints().colorSchemeChanged.connect(
                lambda _s: self._apply_theme())
        except Exception:
            pass

        self.sf: SoundFont = None
        self.session: EditSession = None
        self.current_preset = None
        self.velocity = 100
        self.fluid = FluidSynth()
        self._temp_files = []
        self._roll_timer = QTimer(self)
        self._roll_timer.timeout.connect(self._play_roll_once)
        self._midi_in = None
        self.ab_mode = "edited"   # A=original / B=edited
        self.favorites = set()    # {(bank, patch)} 当前文件
        self._collapsed_banks = set()
        self.sustain_latched = False
        self.sustain_space = False
        self._sustained_keys = set()
        self.bend_semitones = 0.0
        self._sample_slot = None
        self._playhead_timer = QTimer(self)
        self._playhead_timer.setInterval(30)
        self._playhead_timer.timeout.connect(self._tick_playhead)

        # 播放池：32 复音，超出抢最旧（voice stealing）
        self._players = []
        for _ in range(32):
            player = QMediaPlayer(self)
            out = QAudioOutput(self)
            player.setAudioOutput(out)
            self._players.append({"player": player, "out": out,
                                  "key": None, "seq": 0})
        self._play_seq = 0
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(4)

        self._build_menu()
        self._build_ui()
        self._build_history_dock()
        self.setStatusBar(QStatusBar())
        self._update_status(tr("status_drop_hint"))
        if initial_path:
            self.open_file(initial_path)

    # ---------- 界面 ----------
    @staticmethod
    def _icon_path():
        candidates = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates += [os.path.join(meipass, "icon.png"),
                           os.path.join(meipass, "icon.ico")]
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        candidates += [os.path.join(exe_dir, "icon.png"),
                       os.path.join(exe_dir, "_internal", "icon.png")]
        here = os.path.dirname(os.path.abspath(__file__))
        candidates += [os.path.join(here, "..", "..", "packaging", "icon.png"),
                       os.path.join(here, "..", "..", "docs", "icon.png")]
        for path in candidates:
            if os.path.isfile(path):
                return os.path.normpath(path)
        return None

    # ---------- 主题 ----------
    def _system_is_dark(self):
        try:
            from PySide6.QtCore import Qt as _Qt
            return (QGuiApplication.styleHints().colorScheme()
                    == _Qt.ColorScheme.Dark)
        except Exception:
            return False

    def _apply_theme(self):
        if self.theme_mode == "dark":
            name = "dark"
        elif self.theme_mode == "light":
            name = "light"
        else:
            name = "dark" if self._system_is_dark() else "light"
        pal = set_theme(name)
        self.setStyleSheet(build_style(pal))
        for widget in (getattr(self, "piano", None),
                       getattr(self, "waveform", None),
                       getattr(self, "roll", None)):
            if widget is not None:
                widget.update()
        if getattr(self, "preset_tree", None) is not None and self.sf:
            self._refresh_preset_table()

    def _set_theme_mode(self, mode):
        self.theme_mode = mode
        self.settings.setValue("theme", mode)
        self.settings.sync()
        for m, action in self.theme_actions.items():
            action.setChecked(m == mode)
        self._apply_theme()

    def _build_menu(self):
        self.menus = {}
        self.actions = {}
        menu_file = self.menuBar().addMenu(tr("menu_file"))
        self.menus["file"] = menu_file
        for key, shortcut, slot in (
                ("act_open", QKeySequence.Open, self._choose_open),
                ("act_save_as", QKeySequence.SaveAs, self._save_as),
                ("act_save", QKeySequence.Save, self._save_overwrite),
                (None, None, None),
                ("act_export_list", None, self._export_list),
                ("act_batch_export", None, self._batch_export),
                (None, None, None),
                ("act_quit", QKeySequence.Quit, self.close)):
            if key is None:
                menu_file.addSeparator()
                continue
            action = QAction(tr(key), self)
            if shortcut:
                action.setShortcut(shortcut)
            action.triggered.connect(slot)
            menu_file.addAction(action)
            self.actions[key] = action

        menu_file.addSeparator()
        self.recent_menu = menu_file.addMenu(tr("menu_recent"))
        self._refresh_recent_menu()

        menu_edit = self.menuBar().addMenu(tr("menu_edit"))
        self.menus["edit"] = menu_edit
        self.action_undo = QAction(tr("act_undo"), self)
        self.action_undo.setShortcut(QKeySequence.Undo)
        self.action_undo.triggered.connect(self._undo)
        self.action_redo = QAction(tr("act_redo"), self)
        self.action_redo.setShortcut(QKeySequence.Redo)
        self.action_redo.triggered.connect(self._redo)
        menu_edit.addActions([self.action_undo, self.action_redo])
        self.actions["act_undo"] = self.action_undo
        self.actions["act_redo"] = self.action_redo
        menu_edit.addSeparator()
        self.action_history = QAction(tr("act_history"), self)
        self.action_history.setCheckable(True)
        self.action_history.triggered.connect(
            lambda checked: self.history_dock.setVisible(checked))
        menu_edit.addAction(self.action_history)
        self.actions["act_history"] = self.action_history

        menu_view = self.menuBar().addMenu(tr("menu_view"))
        self.menus["view"] = menu_view
        menu_theme = menu_view.addMenu(tr("menu_theme"))
        self.menus["theme"] = menu_theme
        theme_group = QActionGroup(self)
        theme_group.setExclusive(True)
        self.theme_actions = {}
        for mode, key in (("system", "theme_system"), ("light", "theme_light"),
                          ("dark", "theme_dark")):
            action = QAction(tr(key), self)
            action.setCheckable(True)
            action.setChecked(mode == self.theme_mode)
            action.triggered.connect(
                lambda _c=False, m=mode: self._set_theme_mode(m))
            theme_group.addAction(action)
            menu_theme.addAction(action)
            self.theme_actions[mode] = action

        menu_tools = self.menuBar().addMenu(tr("menu_tools"))
        self.menus["tools"] = menu_tools
        for key, slot in (("act_import_wav", self._import_wav),
                          ("act_associate", self._associate),
                          ("act_midi_kb", self._connect_midi_keyboard)):
            action = QAction(tr(key), self)
            action.triggered.connect(slot)
            menu_tools.addAction(action)
            self.actions[key] = action

        # 语言菜单：即时切换并持久化
        menu_lang = self.menuBar().addMenu(tr("menu_language"))
        self.menus["language"] = menu_lang
        group = QActionGroup(self)
        group.setExclusive(True)
        self.lang_actions = {}
        for code, label in LANGUAGES.items():
            action = QAction(label, self)
            action.setCheckable(True)
            action.setChecked(code == self.language)
            action.triggered.connect(
                lambda _checked=False, c=code: self._set_language(c))
            group.addAction(action)
            menu_lang.addAction(action)
            self.lang_actions[code] = action

        menu_help = self.menuBar().addMenu(tr("menu_help"))
        self.menus["help"] = menu_help
        action_about = QAction(tr("act_about"), self)
        action_about.triggered.connect(self._about)
        menu_help.addAction(action_about)
        self.actions["act_about"] = action_about

    def _set_language(self, code):
        if code not in LANGUAGES:
            return
        self.language = set_language(code)
        self.settings.setValue("language", code)
        self.settings.sync()
        for c, action in self.lang_actions.items():
            action.setChecked(c == code)
        self._retranslate()

    def _retranslate(self):
        """即时切换全部界面文字（不重启）。"""
        for name, menu in self.menus.items():
            menu.setTitle(tr(f"menu_{name}"))
        for key, action in self.actions.items():
            action.setText(tr(key))
        if not self.sf:
            self.file_label.setText(tr("no_file"))
        else:
            self._refresh_info_label()
        self.open_btn.setText(tr("open_sf2"))
        self.search_edit.setPlaceholderText(tr("search_placeholder"))
        sort_index = self.sort_combo.currentIndex()
        self.sort_combo.blockSignals(True)
        self.sort_combo.clear()
        self.sort_combo.addItems([tr("sort_bank_patch"), tr("sort_name"),
                                  tr("sort_key_range")])
        self.sort_combo.setCurrentIndex(sort_index)
        self.sort_combo.blockSignals(False)
        self.preset_tree.setHeaderLabels(
            ["Bank", "Patch", tr("col_name"), tr("col_keys")])
        for key, btn in self.preset_btns.items():
            btn.setText(tr(key))
        self.tabs.setTabText(0, tr("tab_detail"))
        self.tabs.setTabText(1, tr("tab_samples"))
        self.tabs.setTabText(2, tr("tab_roll"))
        self.vel_label.setText(tr("velocity"))
        self.piano_hint.setText(tr("piano_hint"))
        self.detail_tree.setHeaderLabels([tr("col_item"), tr("col_value")])
        self.edit_zone_btn.setText(tr("edit_zone_btn"))
        self.play_sample_btn.setText(tr("play_sample"))
        self.edit_sample_btn.setText(tr("edit_sample_btn"))
        self.roll_play_btn.setText(
            tr("roll_stop") if self._roll_timer.isActive() else tr("roll_play"))
        self.import_midi_btn.setText(tr("import_midi"))
        self.clear_roll_btn.setText(tr("clear"))
        self.loop_label.setText(tr("loop_beats"))
        self.roll_hint.setText(tr("roll_hint"))
        self._refresh_title()
        if self.sf:
            self._refresh_preset_table()
            self._refresh_sample_list()
            self._refresh_detail()
            if self.current_preset:
                self._on_preset_selected()
            else:
                self._update_status(tr(
                    "opened", name=os.path.basename(self.sf.path)))
        else:
            self._update_status(tr("status_drop_hint"))
        self.waveform.update()
        self.recent_menu.setTitle(tr("menu_recent"))
        self._refresh_recent_menu()
        self.fav_only_check.setText(tr("fav_only"))
        self._refresh_fav_button()
        self.import_wav_btn.setText(tr("btn_import_wav"))
        self.export_sample_btn.setText(tr("export_sample_wav"))
        self.export_samples_btn.setText(tr("export_samples_batch"))
        self.ab_label.setText(tr("ab_label"))
        self.ab_original_btn.setText(tr("ab_original"))
        self.ab_edited_btn.setText(tr("ab_edited"))
        for mode, action in self.theme_actions.items():
            action.setText(tr(f"theme_{mode}"))
        self.sustain_btn.setText(tr("sustain"))
        self.bend_label.setText(tr("pitch_bend"))
        self.export_midi_btn.setText(tr("export_midi"))
        self.batch_zone_btn.setText(tr("batch_edit_btn"))
        self.wave_zoom_in_btn.setText(tr("wave_zoom_in"))
        self.wave_zoom_out_btn.setText(tr("wave_zoom_out"))
        self.wave_fit_btn.setText(tr("wave_zoom_fit"))
        self.wave_hint.setText(tr("wave_hint"))
        self.history_dock.setWindowTitle(tr("history_title"))
        self.history_hint.setText(tr("history_hint"))
        self._refresh_history()

    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 12, 14, 10)
        root.setSpacing(10)

        header = QHBoxLayout()
        self.file_label = QLabel(tr("no_file"))
        self.file_label.setObjectName("title")
        self.info_label = QLabel("")
        self.info_label.setObjectName("muted")
        header.addWidget(self.file_label)
        header.addWidget(self.info_label, 1)
        self.open_btn = QPushButton(tr("open_sf2"))
        self.open_btn.setObjectName("primary")
        self.open_btn.clicked.connect(self._choose_open)
        header.addWidget(self.open_btn)
        root.addLayout(header)

        splitter = QSplitter(Qt.Horizontal)

        # 左：预设列表
        left_layout = QVBoxLayout()
        left_layout.setContentsMargins(10, 10, 10, 10)
        left_layout.setSpacing(8)
        search_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(tr("search_placeholder"))
        self.search_edit.textChanged.connect(self._refresh_preset_table)
        self.sort_combo = QComboBox()
        self.sort_combo.addItems([tr("sort_bank_patch"), tr("sort_name"), tr("sort_key_range")])
        self.sort_combo.currentIndexChanged.connect(self._refresh_preset_table)
        search_row.addWidget(self.search_edit, 1)
        search_row.addWidget(self.sort_combo)
        left_layout.addLayout(search_row)

        self.preset_tree = QTreeWidget()
        self.preset_tree.setColumnCount(4)
        self.preset_tree.setHeaderLabels(["Bank", "Patch", tr("col_name"), tr("col_keys")])
        self.preset_tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.preset_tree.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.preset_tree.setRootIsDecorated(True)
        self.preset_tree.setIndentation(14)
        header_view = self.preset_tree.header()
        header_view.setSectionResizeMode(2, QHeaderView.Stretch)
        for col, width in ((0, 46), (1, 48), (3, 62)):
            header_view.setSectionResizeMode(col, QHeaderView.Fixed)
            self.preset_tree.setColumnWidth(col, width)
        self.preset_tree.itemSelectionChanged.connect(self._on_preset_selected)
        self.preset_tree.itemCollapsed.connect(
            lambda item: self._collapsed_banks.add(item.data(0, Qt.UserRole + 1)))
        self.preset_tree.itemExpanded.connect(
            lambda item: self._collapsed_banks.discard(item.data(0, Qt.UserRole + 1)))
        self.preset_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.preset_tree.customContextMenuRequested.connect(self._preset_context_menu)
        left_layout.addWidget(self.preset_tree, 1)

        preset_btns = QHBoxLayout()
        self.preset_btns = {}
        for key, slot in (("btn_new", self._new_preset), ("btn_copy", self._copy_preset),
                          ("btn_rename_bank", self._edit_preset),
                          ("btn_delete", self._delete_preset)):
            btn = QPushButton(tr(key))
            btn.clicked.connect(slot)
            preset_btns.addWidget(btn)
            self.preset_btns[key] = btn
        left_layout.addLayout(preset_btns)
        fav_row = QHBoxLayout()
        self.fav_only_check = QCheckBox(tr("fav_only"))
        self.fav_only_check.toggled.connect(self._refresh_preset_table)
        self.fav_btn = QPushButton(tr("btn_favorite"))
        self.fav_btn.clicked.connect(self._toggle_favorite)
        self.import_wav_btn = QPushButton(tr("btn_import_wav"))
        self.import_wav_btn.setObjectName("primary")
        self.import_wav_btn.clicked.connect(self._import_wav)
        fav_row.addWidget(self.fav_only_check)
        fav_row.addWidget(self.fav_btn)
        fav_row.addStretch(1)
        fav_row.addWidget(self.import_wav_btn)
        left_layout.addLayout(fav_row)
        splitter.addWidget(_card(left_layout))

        # 右：标签页
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_detail_tab(), tr("tab_detail"))
        self.tabs.addTab(self._build_sample_tab(), tr("tab_samples"))
        self.tabs.addTab(self._build_roll_tab(), tr("tab_roll"))
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        root.addWidget(splitter, 1)

        # 底部：键盘试音
        bottom_layout = QVBoxLayout()
        bottom_layout.setContentsMargins(10, 8, 10, 10)
        bottom_layout.setSpacing(6)
        vel_row = QHBoxLayout()
        self.vel_label = QLabel(tr("velocity"))
        self.vel_label.setObjectName("muted")
        self.vel_slider = QSlider(Qt.Horizontal)
        self.vel_slider.setRange(1, 127)
        self.vel_slider.setValue(100)
        self.vel_slider.setFixedWidth(180)
        self.vel_value = QLabel("100")
        self.vel_slider.valueChanged.connect(
            lambda v: (setattr(self, "velocity", v), self.vel_value.setText(str(v))))
        self.piano_hint = QLabel(tr("piano_hint"))
        self.piano_hint.setObjectName("muted")
        vel_row.addWidget(self.vel_label)
        vel_row.addWidget(self.vel_slider)
        vel_row.addWidget(self.vel_value)
        vel_row.addStretch(1)
        self.ab_label = QLabel(tr("ab_label"))
        self.ab_label.setObjectName("muted")
        self.ab_original_btn = QPushButton(tr("ab_original"))
        self.ab_original_btn.setCheckable(True)
        self.ab_edited_btn = QPushButton(tr("ab_edited"))
        self.ab_edited_btn.setCheckable(True)
        self.ab_edited_btn.setChecked(True)
        self.ab_original_btn.clicked.connect(
            lambda: self._set_ab_mode("original"))
        self.ab_edited_btn.clicked.connect(
            lambda: self._set_ab_mode("edited"))
        vel_row.addWidget(self.ab_label)
        vel_row.addWidget(self.ab_original_btn)
        vel_row.addWidget(self.ab_edited_btn)
        self.sustain_btn = QPushButton(tr("sustain"))
        self.sustain_btn.setCheckable(True)
        self.sustain_btn.setToolTip(tr("sustain_hint"))
        self.sustain_btn.toggled.connect(self._set_sustain_latched)
        vel_row.addWidget(self.sustain_btn)
        self.bend_label = QLabel(tr("pitch_bend"))
        self.bend_label.setObjectName("muted")
        self.bend_slider = QSlider(Qt.Horizontal)
        self.bend_slider.setRange(-100, 100)
        self.bend_slider.setValue(0)
        self.bend_slider.setFixedWidth(110)
        self.bend_slider.valueChanged.connect(self._set_bend)
        self.bend_slider.sliderReleased.connect(
            lambda: self.bend_slider.setValue(0))
        vel_row.addWidget(self.bend_label)
        vel_row.addWidget(self.bend_slider)
        vel_row.addWidget(self.piano_hint)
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
        self.detail_tree.setSelectionMode(
            QAbstractItemView.ExtendedSelection)
        self.detail_tree.setHeaderLabels([tr("col_item"), tr("col_value")])
        self.detail_tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        layout.addWidget(self.detail_tree, 1)
        zone_btns = QHBoxLayout()
        self.edit_zone_btn = QPushButton(tr("edit_zone_btn"))
        self.edit_zone_btn.clicked.connect(self._edit_zone)
        zone_btns.addWidget(self.edit_zone_btn)
        self.batch_zone_btn = QPushButton(tr("batch_edit_btn"))
        self.batch_zone_btn.clicked.connect(self._batch_edit_zones)
        zone_btns.addWidget(self.batch_zone_btn)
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
        self.sample_list.setSelectionMode(
            QAbstractItemView.ExtendedSelection)
        self.sample_list.currentRowChanged.connect(self._on_sample_selected)
        layout.addWidget(self.sample_list, 1)
        self.waveform = WaveformWidget()
        layout.addWidget(self.waveform)
        zoom_row = QHBoxLayout()
        self.wave_zoom_in_btn = QPushButton(tr("wave_zoom_in"))
        self.wave_zoom_in_btn.clicked.connect(lambda: self.waveform.zoom(1.6))
        self.wave_zoom_out_btn = QPushButton(tr("wave_zoom_out"))
        self.wave_zoom_out_btn.clicked.connect(lambda: self.waveform.zoom(0.625))
        self.wave_fit_btn = QPushButton(tr("wave_zoom_fit"))
        self.wave_fit_btn.clicked.connect(self.waveform.zoom_fit)
        self.wave_hint = QLabel(tr("wave_hint"))
        self.wave_hint.setObjectName("muted")
        zoom_row.addWidget(self.wave_zoom_in_btn)
        zoom_row.addWidget(self.wave_zoom_out_btn)
        zoom_row.addWidget(self.wave_fit_btn)
        zoom_row.addWidget(self.wave_hint)
        zoom_row.addStretch(1)
        layout.addLayout(zoom_row)
        btns = QHBoxLayout()
        self.play_sample_btn = QPushButton(tr("play_sample"))
        self.play_sample_btn.clicked.connect(self._play_sample)
        self.edit_sample_btn = QPushButton(tr("edit_sample_btn"))
        self.edit_sample_btn.clicked.connect(self._edit_sample)
        btns.addWidget(self.play_sample_btn)
        btns.addWidget(self.edit_sample_btn)
        self.export_sample_btn = QPushButton(tr("export_sample_wav"))
        self.export_sample_btn.clicked.connect(self._export_sample)
        self.export_samples_btn = QPushButton(tr("export_samples_batch"))
        self.export_samples_btn.clicked.connect(self._export_samples_batch)
        btns.addWidget(self.export_sample_btn)
        btns.addWidget(self.export_samples_btn)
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
        self.roll_play_btn = QPushButton(tr("roll_play"))
        self.roll_play_btn.setObjectName("primary")
        self.roll_play_btn.clicked.connect(self._toggle_roll)
        self.import_midi_btn = QPushButton(tr("import_midi"))
        self.import_midi_btn.clicked.connect(self._import_midi)
        self.clear_roll_btn = QPushButton(tr("clear"))
        self.clear_roll_btn.clicked.connect(self._clear_roll)
        self.export_midi_btn = QPushButton(tr("export_midi"))
        self.export_midi_btn.clicked.connect(self._export_midi)
        bpm_label = QLabel("BPM")
        bpm_label.setObjectName("muted")
        self.bpm_spin = QSpinBox()
        self.bpm_spin.setRange(30, 300)
        self.bpm_spin.setValue(120)
        self.bpm_spin.valueChanged.connect(
            lambda v: setattr(self.roll, "bpm", float(v)))
        self.loop_label = QLabel(tr("loop_beats"))
        self.loop_label.setObjectName("muted")
        self.loop_spin = QSpinBox()
        self.loop_spin.setRange(1, 64)
        self.loop_spin.setValue(8)
        self.loop_spin.valueChanged.connect(
            lambda v: (setattr(self.roll, "loop_beats", float(v)), self.roll.update()))
        self.roll_hint = QLabel(tr("roll_hint"))
        self.roll_hint.setObjectName("muted")
        controls.addWidget(self.roll_play_btn)
        controls.addWidget(self.import_midi_btn)
        controls.addWidget(self.export_midi_btn)
        controls.addWidget(self.clear_roll_btn)
        controls.addWidget(bpm_label)
        controls.addWidget(self.bpm_spin)
        controls.addWidget(self.loop_label)
        controls.addWidget(self.loop_spin)
        controls.addStretch(1)
        layout.addLayout(controls)
        layout.addWidget(self.roll_hint)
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
        self.setWindowTitle(f"{tr('app_name')} — {name}{dirty}" if name
                            else tr("app_name"))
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
            self, tr("dlg_open_sf2"), "", tr("filter_sf2_all"))
        if path:
            self.open_file(path)

    def open_file(self, path: str):
        try:
            sf = SoundFont(path)
        except Exception as exc:
            QMessageBox.warning(self, tr("open_failed"),
                                tr("open_failed_msg", error=exc))
            return
        if self.sf:
            self.sf.close()
        self.sf = sf
        self.session = EditSession(sf)
        self.current_preset = None
        self.file_label.setText(os.path.basename(path))
        note_cache.clear()
        self._refresh_info_label()
        if self.fluid.available:
            self.fluid.load(path)
        self._remember_recent(path)
        self._load_favorites()
        self._refresh_preset_table()
        self._refresh_sample_list()
        self._refresh_title()
        self._refresh_history()
        if sf.warnings:
            self._update_status(tr("opened_with_warnings",
                                   warnings="; ".join(sf.warnings[:3])))
        else:
            self._update_status(tr("opened", name=os.path.basename(path)))

    def _refresh_info_label(self):
        if not self.sf:
            self.info_label.setText("")
            return
        sf = self.sf
        text = tr("file_info", mb=sf.file_size / 1024 / 1024,
                  presets=len(sf.presets), instruments=len(sf.instruments),
                  samples=len(sf.samples))
        if sf.info.get("INAM"):
            text += f" · {sf.info['INAM']}"
        self.info_label.setText(text)

    # ---------- 预设列表 ----------
    def _visible_presets(self):
        if not self.sf:
            return []
        presets = list(self.sf.presets)
        keyword = self.search_edit.text().strip().lower()
        if keyword:
            presets = [p for p in presets if keyword in p.name.lower()]
        if getattr(self, "fav_only_check", None) is not None and \
                self.fav_only_check.isChecked():
            presets = [p for p in presets
                       if (p.bank, p.patch) in self.favorites]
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
        self._visible = presets
        searching = bool(self.search_edit.text().strip()) or \
            self.fav_only_check.isChecked()
        groups = {}
        for preset in presets:
            groups.setdefault(preset.bank, []).append(preset)
        # 记住当前选中，刷新后恢复
        current_id = id(self.current_preset) if self.current_preset else None
        self.preset_tree.blockSignals(True)
        self.preset_tree.clear()
        pal = palette()
        group_font = QFont()
        group_font.setBold(True)
        for bank in sorted(groups):
            members = groups[bank]
            if bank == 0:
                label = tr("bank_melodic", bank=bank, n=len(members))
            elif bank >= 128:
                label = tr("bank_drums", bank=bank, n=len(members))
            else:
                label = tr("bank_other", bank=bank, n=len(members))
            group_item = QTreeWidgetItem([label, "", "", ""])
            group_item.setFont(0, group_font)
            group_item.setBackground(0, QBrush(QColor(pal["group_bg"])))
            group_item.setData(0, Qt.UserRole + 1, bank)
            self.preset_tree.addTopLevelItem(group_item)
            group_item.setFirstColumnSpanned(True)
            for preset in members:
                lo, hi = self.sf.preset_key_range(preset)
                star = "★ " if (preset.bank, preset.patch) in self.favorites else ""
                item = QTreeWidgetItem(
                    [str(preset.bank), str(preset.patch),
                     star + preset.name, f"{lo}–{hi}"])
                item.setData(0, Qt.UserRole, id(preset))
                for col in (0, 1, 3):
                    item.setTextAlignment(col, Qt.AlignCenter)
                group_item.addChild(item)
                if id(preset) == current_id:
                    item.setSelected(True)
            group_item.setExpanded(searching or bank not in self._collapsed_banks)
        self.preset_tree.blockSignals(False)

    def _selected_preset(self):
        item = self.preset_tree.currentItem()
        if item is not None:
            pid = item.data(0, Qt.UserRole)
            if pid is not None:
                for preset in getattr(self, "_visible", []):
                    if id(preset) == pid:
                        return preset
        return self.current_preset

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
        self._refresh_fav_button()
        self._update_status(tr("preset_status", name=preset.name,
                               bank=preset.bank, patch=preset.patch,
                               lo=lo, hi=hi))
        self._prewarm(preset)

    def _refresh_detail(self):
        self.detail_tree.clear()
        if not self.sf or not self.current_preset:
            return
        preset = self.current_preset
        root = QTreeWidgetItem([tr("tree_preset", name=preset.name),
                                f"Bank {preset.bank} · Patch {preset.patch}"])
        self.detail_tree.addTopLevelItem(root)
        for zi, zone in enumerate(preset.zones):
            zitem = QTreeWidgetItem([tr("tree_preset_zone", n=zi + 1), ""])
            root.addChild(zitem)
            for g in zone.generators:
                zitem.addChild(QTreeWidgetItem([g.describe(), ""]))
            for idx in [zone.gen(41).amount] if zone.gen(41) else []:
                if not (0 <= idx < len(self.sf.instruments)):
                    continue
                instrument = self.sf.instruments[idx]
                iitem = QTreeWidgetItem([tr("tree_instrument", name=instrument.name), f"#{idx}"])
                zitem.addChild(iitem)
                for izi, izone in enumerate(instrument.zones):
                    iz_item = QTreeWidgetItem([tr("tree_inst_zone", n=izi + 1), ""])
                    iz_item.setData(0, Qt.UserRole, (idx, izi))
                    iitem.addChild(iz_item)
                    for g in izone.generators:
                        text = g.describe()
                        if g.oper == GEN_SAMPLE_ID and 0 <= g.amount < len(self.sf.samples):
                            text += f" ({self.sf.samples[g.amount].name})"
                        iz_item.addChild(QTreeWidgetItem([text, ""]))
        self.detail_tree.expandToDepth(2)
        if self.sf.info:
            info_item = QTreeWidgetItem([tr("tree_file_info"), ""])
            self.detail_tree.addTopLevelItem(info_item)
            for key, value in self.sf.info.items():
                if len(str(value)) < 200:
                    label_key = f"info_{key}"
                    label = tr(label_key)
                    info_item.addChild(QTreeWidgetItem(
                        [key if label == label_key else label, str(value)]))

    # ---------- 采样页 ----------
    def _refresh_sample_list(self):
        self.sample_list.clear()
        if not self.sf:
            return
        for i, sh in enumerate(self.sf.samples):
            root = note_name(sh.original_pitch) if sh.original_pitch < 128 else "—"
            self.sample_list.addItem(QListWidgetItem(tr(
                "sample_row", i=i, name=sh.name, length=sh.length,
                rate=sh.sample_rate, root=root)))

    def _on_sample_selected(self, row):
        if not self.sf or row < 0 or row >= len(self.sf.samples):
            return
        sh = self.sf.samples[row]
        try:
            data = self.sf.read_sample(row)
        except Exception as exc:
            self._update_status(tr("sample_read_failed", error=exc))
            return
        loop = None
        if sh.end_loop > sh.start_loop:
            loop = (sh.start_loop - sh.start, sh.end_loop - sh.start)
        self.waveform.set_sample(
            data, loop, tr("sample_title", name=sh.name, length=len(data),
                           rate=sh.sample_rate))

    def _play_sample(self):
        row = self.sample_list.currentRow()
        if not self.sf or row < 0:
            return
        sf = self.sf
        sh = sf.samples[row]
        self._sample_len = sh.length
        self._sample_rate = sh.sample_rate or 44100

        def play(wav, _k):
            self._sample_slot = self._play_wav(wav, None)
            self.waveform.set_playhead(0)
            self._playhead_timer.start()

        task = _RenderTask(lambda: render_sample(sf, row))
        task.signals.done.connect(play)
        self._thread_pool.start(task)

    def _tick_playhead(self):
        slot = self._sample_slot
        if slot is None:
            self._playhead_timer.stop()
            return
        player = slot["player"]
        if player.playbackState() != QMediaPlayer.PlayingState:
            self._playhead_timer.stop()
            self.waveform.set_playhead(None)
            self._sample_slot = None
            return
        pos_ms = player.position()
        sample_pos = int(pos_ms / 1000.0 * getattr(self, "_sample_rate", 44100))
        self.waveform.set_playhead(
            min(sample_pos, getattr(self, "_sample_len", sample_pos)))

    # ---------- 试音 ----------
    def _play_wav(self, wav_bytes: bytes, key: int = None):
        """播放池播放：找空闲播放器，全忙时抢最旧的（32 复音上限）。"""
        if not wav_bytes:
            return
        fd, path = tempfile.mkstemp(prefix="sf2reader-", suffix=".wav")
        with os.fdopen(fd, "wb") as fh:
            fh.write(wav_bytes)
        self._temp_files.append(path)
        slot = None
        for cand in self._players:
            if cand["player"].playbackState() != QMediaPlayer.PlayingState:
                slot = cand
                break
        if slot is None:
            slot = min(self._players, key=lambda c: c["seq"])
            slot["player"].stop()
        self._play_seq += 1
        slot["seq"] = self._play_seq
        slot["key"] = key
        slot["player"].setSource(QUrl.fromLocalFile(path))
        slot["player"].play()
        return slot

    def _stop_key(self, key: int):
        for slot in self._players:
            if slot["key"] == key:
                slot["player"].stop()
                slot["key"] = None

    def _render_async(self, fn, key: int = None):
        task = _RenderTask(fn, -1 if key is None else key)
        task.signals.done.connect(
            lambda wav, k: self._play_wav(wav, None if k < 0 else k))
        self._thread_pool.start(task)

    def _prewarm(self, preset):
        """选中预设后后台预渲染常用音，第一次弹就不等。"""
        if self.fluid.available or not self.sf:
            return
        sf, vel = self.sf, self.velocity
        for key in (60, 64, 67, 72):
            if note_cache.get(sf, preset, key, vel, 2.5, 1.8) is None:
                task = _RenderTask(
                    lambda k=key: render_note(sf, preset, k, vel,
                                              duration=2.5, release_at=1.8))
                self._thread_pool.start(task)

    def _note_on(self, key: int, vel: int = None):
        if not self.sf or not self.current_preset:
            self._update_status(tr("select_preset_first"))
            return
        vel = self.velocity if vel is None else vel
        self._sustained_keys.discard(key)
        sf, preset, use_fluid = self._audition()
        if use_fluid:
            if self.current_preset:
                self.fluid.program_select(self.current_preset.bank,
                                          self.current_preset.patch)
            self.fluid.note_on(key, vel)
            return
        bend = self.bend_semitones
        cached = note_cache.get(sf, preset, key, vel, 2.5, 1.8, bend)
        if cached is not None:
            self._play_wav(cached, key)
        else:
            self._render_async(
                lambda: render_note(sf, preset, key, vel,
                                    duration=2.5, release_at=1.8,
                                    bend_semitones=bend), key)

    def _sustain_active(self):
        return self.sustain_latched or self.sustain_space

    def _note_off(self, key: int):
        if self._sustain_active():
            self._sustained_keys.add(key)
            return
        if self.fluid.available:
            self.fluid.note_off(key)
        self._stop_key(key)

    def _release_sustain(self):
        if self._sustain_active():
            return
        for key in list(self._sustained_keys):
            if self.fluid.available:
                self.fluid.note_off(key)
            self._stop_key(key)
        self._sustained_keys.clear()

    def _set_sustain_latched(self, on):
        self.sustain_latched = bool(on)
        if self.fluid.available:
            self.fluid.sustain(self._sustain_active())
        if not on:
            self._release_sustain()

    def _set_bend(self, value):
        # 滑杆 -100..100 -> ±2 半音
        self.bend_semitones = value / 50.0
        if self.fluid.available:
            self.fluid.pitch_bend(int(value / 100.0 * 8191))

    def keyPressEvent(self, event):
        if event.isAutoRepeat() or isinstance(self.focusWidget(), QLineEdit):
            return super().keyPressEvent(event)
        if event.key() == Qt.Key_Space:
            self.sustain_space = True
            self.sustain_btn.setChecked(True)
            if self.fluid.available:
                self.fluid.sustain(True)
            return
        key = KEY_MAP.get(event.text().lower())
        if key is not None:
            self.piano.press(key)
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.isAutoRepeat():
            return super().keyReleaseEvent(event)
        if event.key() == Qt.Key_Space:
            self.sustain_space = False
            if not self.sustain_latched:
                self.sustain_btn.setChecked(False)
            if self.fluid.available:
                self.fluid.sustain(self._sustain_active())
            self._release_sustain()
            return
        key = KEY_MAP.get(event.text().lower())
        if key is not None:
            self.piano.release(key)
            return
        super().keyReleaseEvent(event)

    # ---------- 钢琴卷帘 ----------
    def _toggle_roll(self):
        if self._roll_timer.isActive():
            self._roll_timer.stop()
            self._stop_key(-2)
            self.roll_play_btn.setText(tr("roll_play"))
            return
        if not self.sf or not self.current_preset:
            self._update_status(tr("select_preset_first"))
            return
        self._play_roll_once()
        loop_sec = self.roll.loop_beats * 60.0 / self.roll.bpm
        self._roll_timer.start(int(loop_sec * 1000))
        self.roll_play_btn.setText(tr("roll_stop"))

    def _play_roll_once(self):
        if not self.sf or not self.current_preset:
            return
        notes = [n for n in self.roll.notes_seconds()
                 if n[0] < self.roll.loop_beats * 60.0 / self.roll.bpm]
        sf, preset, _use_fluid = self._audition()
        bend = self.bend_semitones
        self._render_async(
            lambda: render_notes(sf, preset, notes, tail=0.3,
                                 bend_semitones=bend), -2)

    def _export_midi(self):
        notes = self.roll.notes_seconds()
        if not notes:
            self._update_status(tr("roll_empty"))
            return
        path, _ = QFileDialog.getSaveFileName(
            self, tr("dlg_export_midi"), "piano-roll.mid", tr("filter_midi"))
        if not path:
            return
        if not path.lower().endswith((".mid", ".midi")):
            path += ".mid"
        try:
            count = write_midi_file(path, notes, bpm=self.roll.bpm)
        except Exception as exc:
            QMessageBox.warning(self, tr("export_failed"), str(exc))
            return
        self._update_status(tr("midi_exported", n=count, path=path))

    def _import_midi(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("dlg_import_midi"), "", tr("filter_midi"))
        if not path:
            return
        try:
            result = parse_midi_file(path)
        except Exception as exc:
            QMessageBox.warning(self, tr("import_failed"), str(exc))
            return
        self.roll.set_notes_seconds(result["notes"], result["bpm"])
        self.bpm_spin.setValue(int(result["bpm"]))
        self.loop_spin.setValue(int(self.roll.loop_beats))
        self._update_status(tr("imported_notes", n=len(result["notes"])))

    def _clear_roll(self):
        self.roll.notes = []
        self.roll.selected = None
        self.roll.update()

    # ---------- 撤销历史面板 ----------
    def _build_history_dock(self):
        self.history_dock = QDockWidget(tr("history_title"), self)
        self.history_dock.setAllowedAreas(Qt.RightDockWidgetArea)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        self.history_hint = QLabel(tr("history_hint"))
        self.history_hint.setObjectName("muted")
        self.history_list = QListWidget()
        self.history_list.itemClicked.connect(self._history_clicked)
        layout.addWidget(self.history_hint)
        layout.addWidget(self.history_list, 1)
        self.history_dock.setWidget(page)
        self.addDockWidget(Qt.RightDockWidgetArea, self.history_dock)
        self.history_dock.hide()
        self.history_dock.visibilityChanged.connect(
            lambda visible: self.action_history.setChecked(visible))
        self._refresh_history()

    def _refresh_history(self):
        if not hasattr(self, "history_list"):
            return
        self.history_list.clear()
        if not self.session:
            item = QListWidgetItem(tr("history_empty"))
            item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            self.history_list.addItem(item)
            return
        labels, current = self.session.history()
        pal = palette()
        for i, label in enumerate(labels):
            item = QListWidgetItem(f"{i}. {label}")
            item.setData(Qt.UserRole, i)
            if i == current:
                font = QFont()
                font.setBold(True)
                item.setFont(font)
                item.setBackground(QBrush(QColor(pal["accent_soft"])))
            elif i > current:
                item.setForeground(QBrush(QColor(pal["muted"])))
            self.history_list.addItem(item)
        self.history_list.setCurrentRow(current)

    def _history_clicked(self, item):
        index = item.data(Qt.UserRole)
        if index is None or not self.session:
            return
        if self.session.jump_to(index):
            self._after_edit()

    # ---------- 编辑 ----------
    def _after_edit(self):
        note_cache.clear()
        # 撤销/历史跳转恢复的是快照副本，按 Bank/Patch 重新绑定当前预设
        if self.sf and self.current_preset is not None:
            cur = self.current_preset
            match = None
            for cand in self.sf.presets:
                if cand is cur:
                    match = cand
                    break
                if (cand.bank, cand.patch) == (cur.bank, cur.patch):
                    match = match or cand
            self.current_preset = match
        self._refresh_preset_table()
        self._refresh_sample_list()
        self._refresh_detail()
        self._refresh_title()
        self._refresh_history()

    def _undo(self):
        if self.session and self.session.undo():
            self._after_edit()
            self._update_status(tr("undone"))

    def _redo(self):
        if self.session and self.session.redo():
            self._after_edit()
            self._update_status(tr("redone"))

    def _preset_context_menu(self, pos):
        menu = QMenu(self)
        for key, slot in (("ctx_edit_preset", self._edit_preset),
                          ("ctx_copy_preset", self._copy_preset),
                          ("ctx_delete_preset", self._delete_preset)):
            action = QAction(tr(key), self)
            action.triggered.connect(slot)
            menu.addAction(action)
        menu.exec(self.preset_tree.viewport().mapToGlobal(pos))

    def _edit_preset(self):
        preset = self._selected_preset()
        if not preset:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("dlg_edit_preset"))
        form = QFormLayout(dialog)
        name_edit = QLineEdit(preset.name)
        bank_spin = QSpinBox()
        bank_spin.setRange(0, 65535)
        bank_spin.setValue(preset.bank)
        patch_spin = QSpinBox()
        patch_spin.setRange(0, 65535)
        patch_spin.setValue(preset.patch)
        form.addRow(tr("field_name"), name_edit)
        form.addRow("Bank", bank_spin)
        form.addRow("Patch", patch_spin)
        btns = QHBoxLayout()
        ok_btn = QPushButton(tr("btn_ok"))
        ok_btn.setObjectName("primary")
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn = QPushButton(tr("btn_cancel"))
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
                self, tr("dup_title"),
                tr("dup_msg", bank=bank_spin.value(),
                   patch=patch_spin.value(), name=dup.name))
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
        if QMessageBox.question(
                self, tr("delete_preset_title"),
                tr("delete_preset_msg", name=preset.name)) != QMessageBox.Yes:
            return
        self.session.delete_preset(preset)
        self.current_preset = None
        self._after_edit()

    def _new_preset(self):
        if not self.sf:
            return
        name, ok = QInputDialog.getText(
            self, tr("new_preset_title"), tr("name_prompt"),
            text=tr("new_preset_name"))
        if ok:
            self.session.new_preset(name=name)
            self._after_edit()

    def _edit_zone(self):
        item = self.detail_tree.currentItem()
        data = item.data(0, Qt.UserRole) if item else None
        if not data:
            QMessageBox.information(self, tr("edit_zone_title"),
                                    tr("edit_zone_pick"))
            return
        inst_idx, zone_idx = data
        zone = self.sf.instruments[inst_idx].zones[zone_idx]
        from ..model import (GEN_ATTACK_VOL_ENV, GEN_DECAY_VOL_ENV,
                             GEN_FINE_TUNE, GEN_INITIAL_ATTENUATION,
                             GEN_OVERRIDING_ROOT_KEY, GEN_PAN,
                             GEN_RELEASE_VOL_ENV, GEN_SUSTAIN_VOL_ENV)
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("dlg_edit_zone"))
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
        labels = {k: tr(f"zone_{k}") for k in
                  ("key_lo", "key_hi", "vel_lo", "vel_hi", "root", "fine",
                   "atten", "pan", "attack", "decay", "sustain", "release")}
        for key, label in labels.items():
            form.addRow(label, fields[key])
        btns = QHBoxLayout()
        ok_btn = QPushButton(tr("btn_ok"))
        ok_btn.setObjectName("primary")
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn = QPushButton(tr("btn_cancel"))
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

    def _selected_zones(self):
        zones = []
        for item in self.detail_tree.selectedItems():
            data = item.data(0, Qt.UserRole)
            if data:
                inst_idx, zone_idx = data
                if 0 <= inst_idx < len(self.sf.instruments):
                    inst = self.sf.instruments[inst_idx]
                    if 0 <= zone_idx < len(inst.zones):
                        zones.append(inst.zones[zone_idx])
        return zones

    def _batch_edit_zones(self):
        if not self.sf:
            return
        zones = self._selected_zones()
        if not zones:
            QMessageBox.information(self, tr("batch_edit_title"),
                                    tr("batch_pick"))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("batch_edit_title"))
        form = QFormLayout(dialog)
        form.addRow(QLabel(tr("batch_count", n=len(zones))))
        # (字段, 标签键, 最小, 最大, 是否支持绝对模式)
        specs = [
            ("attenuation", "batch_attenuation", -1440, 1440, True),
            ("pan", "batch_pan", -500, 500, True),
            ("fine_tune", "batch_fine", -99, 99, True),
            ("coarse_tune", "batch_coarse", -120, 120, True),
            ("key_lo", "batch_key_lo", -127, 127, False),
            ("key_hi", "batch_key_hi", -127, 127, False),
            ("vel_lo", "batch_vel_lo", -127, 127, False),
            ("vel_hi", "batch_vel_hi", -127, 127, False),
            ("root_key", "batch_root", -1, 127, False),
        ]
        rows = {}
        for field, label_key, lo, hi, allow_abs in specs:
            check = QCheckBox(tr(label_key))
            mode = QComboBox()
            mode.addItem(tr("batch_mode_delta"), "delta")
            if allow_abs:
                mode.addItem(tr("batch_mode_abs"), "abs")
            elif field == "root_key":
                mode.clear()
                mode.addItem(tr("batch_mode_abs"), "abs")
            spin = QSpinBox()
            spin.setRange(lo, hi)
            row = QHBoxLayout()
            row.addWidget(mode)
            row.addWidget(spin)
            form.addRow(check, row)
            rows[field] = (check, mode, spin)
        btns = QHBoxLayout()
        ok_btn = QPushButton(tr("btn_ok"))
        ok_btn.setObjectName("primary")
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn = QPushButton(tr("btn_cancel"))
        cancel_btn.clicked.connect(dialog.reject)
        btns.addStretch(1)
        btns.addWidget(cancel_btn)
        btns.addWidget(ok_btn)
        form.addRow(btns)
        if dialog.exec() != QDialog.Accepted:
            return
        changes = {}
        for field, (check, mode, spin) in rows.items():
            if check.isChecked():
                changes[field] = (mode.currentData(), spin.value())
        if not changes:
            self._update_status(tr("batch_none"))
            return
        count = self.session.batch_edit_zones(zones, changes)
        self._after_edit()
        self._update_status(tr("batch_done", n=count))

    def _edit_sample(self):
        row = self.sample_list.currentRow()
        if not self.sf or row < 0:
            return
        sh = self.sf.samples[row]
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("dlg_edit_sample"))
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
        form.addRow(tr("field_name"), name_edit)
        form.addRow(tr("sample_loop_start"), loop_start)
        form.addRow(tr("sample_loop_end"), loop_end)
        form.addRow(tr("sample_pitch"), pitch_spin)
        form.addRow(tr("sample_pitch_corr"), corr_spin)
        btns = QHBoxLayout()
        ok_btn = QPushButton(tr("btn_ok"))
        ok_btn.setObjectName("primary")
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn = QPushButton(tr("btn_cancel"))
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
            self, tr("dlg_save_as"), "", tr("filter_sf2"))
        if not path:
            return
        if not path.lower().endswith(".sf2"):
            path += ".sf2"
        try:
            save_soundfont(self.sf, path, backup=False)
        except Exception as exc:
            QMessageBox.warning(self, tr("save_failed"), str(exc))
            return
        self.session.mark_saved()
        self._refresh_title()
        self._update_status(tr("saved_as", path=path))

    def _save_overwrite(self):
        if not self.sf:
            return
        if QMessageBox.question(
                self, tr("overwrite_title"),
                tr("overwrite_msg",
                   name=os.path.basename(self.sf.path))) != QMessageBox.Yes:
            return
        try:
            save_soundfont(self.sf, self.sf.path, backup=True)
        except Exception as exc:
            QMessageBox.warning(self, tr("save_failed"), str(exc))
            return
        self.session.mark_saved()
        self._refresh_title()
        self._update_status(tr("saved_backup"))

    def _export_list(self):
        if not self.sf:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, tr("dlg_export_list"), "",
            "CSV (*.csv);;TXT (*.txt);;JSON (*.json)")
        if not path:
            return
        try:
            export_file(self.sf, path)
        except Exception as exc:
            QMessageBox.warning(self, tr("export_failed"), str(exc))
            return
        self._update_status(tr("exported_to", path=path))

    def _batch_export(self):
        input_dir = QFileDialog.getExistingDirectory(self, tr("dlg_pick_sf2_folder"))
        if not input_dir:
            return
        output_dir = QFileDialog.getExistingDirectory(self, tr("dlg_pick_output_folder"))
        if not output_dir:
            return
        fmt, ok = QInputDialog.getItem(
            self, tr("export_format_title"), tr("export_format_prompt"),
                                       ["csv", "txt", "json"], 0, False)
        if not ok:
            return
        result = batch_export(input_dir, output_dir, fmt, recursive=True)
        QMessageBox.information(
            self, tr("batch_done_title"),
            tr("batch_done_msg", ok=len(result["ok"]),
               failed=len(result["failed"]), summary=result["summary"]))

    # ---------- 最近打开 / 收藏 ----------
    def _recent_files(self):
        files = self.settings.value("recent_files", [])
        if isinstance(files, str):
            files = [files]
        return list(files or [])

    def _refresh_recent_menu(self):
        self.recent_menu.clear()
        files = self._recent_files()
        if not files:
            action = QAction(tr("recent_empty"), self)
            action.setEnabled(False)
            self.recent_menu.addAction(action)
            return
        for path in files:
            action = QAction(os.path.basename(path), self)
            action.setToolTip(path)
            action.triggered.connect(
                lambda _c=False, p=path: self._open_recent(p))
            self.recent_menu.addAction(action)
        self.recent_menu.addSeparator()
        clear = QAction(tr("recent_clear"), self)
        clear.triggered.connect(self._clear_recent)
        self.recent_menu.addAction(clear)

    def _open_recent(self, path):
        if not os.path.isfile(path):
            self._update_status(tr("recent_missing", path=path))
            files = [f for f in self._recent_files() if f != path]
            self.settings.setValue("recent_files", files)
            self.settings.sync()
            self._refresh_recent_menu()
            return
        self.open_file(path)

    def _clear_recent(self):
        self.settings.setValue("recent_files", [])
        self.settings.sync()
        self._refresh_recent_menu()

    def _remember_recent(self, path):
        path = os.path.abspath(path)
        files = [f for f in self._recent_files() if f != path]
        files.insert(0, path)
        self.settings.setValue("recent_files", files[:10])
        self.settings.sync()
        self._refresh_recent_menu()

    def _load_favorites(self):
        self.favorites = set()
        if not self.sf:
            return
        try:
            all_favs = json.loads(
                self.settings.value("favorites_json", "{}") or "{}")
        except (ValueError, TypeError):
            all_favs = {}
        for bank, patch in all_favs.get(self.sf.path, []):
            self.favorites.add((int(bank), int(patch)))

    def _save_favorites(self):
        if not self.sf:
            return
        try:
            all_favs = json.loads(
                self.settings.value("favorites_json", "{}") or "{}")
        except (ValueError, TypeError):
            all_favs = {}
        if self.favorites:
            all_favs[self.sf.path] = sorted(self.favorites)
        else:
            all_favs.pop(self.sf.path, None)
        self.settings.setValue("favorites_json", json.dumps(all_favs))
        self.settings.sync()

    def _refresh_fav_button(self):
        preset = self.current_preset
        on = bool(preset and (preset.bank, preset.patch) in self.favorites)
        self.fav_btn.setText(tr("btn_favorite_on") if on
                             else tr("btn_favorite"))

    def _toggle_favorite(self):
        preset = self._selected_preset()
        if not preset:
            return
        key = (preset.bank, preset.patch)
        if key in self.favorites:
            self.favorites.discard(key)
        else:
            self.favorites.add(key)
        self._save_favorites()
        self._refresh_fav_button()
        self._refresh_preset_table()

    # ---------- A/B 对比试听 ----------
    def _set_ab_mode(self, mode):
        self.ab_mode = mode
        self.ab_original_btn.setChecked(mode == "original")
        self.ab_edited_btn.setChecked(mode == "edited")
        self._update_status(tr("ab_status_original" if mode == "original"
                               else "ab_status_edited"))

    def _audition(self):
        """返回 (sf, preset, use_fluid)：A 侧用打开时的原始快照，
        B 侧用当前编辑状态（有未保存修改时走回退合成，FluidSynth
        里还是原文件）。"""
        if self.ab_mode == "original" and self.session is not None:
            presets, instruments, samples, new_data = \
                self.session.original_snapshot()
            preset = None
            cur = self.current_preset
            for cand in presets:
                if cur and (cand.bank, cand.patch) == (cur.bank, cur.patch):
                    preset = cand
                    break
            if preset is None and presets:
                preset = presets[0]
            sf = copy.copy(self.sf)
            sf.presets, sf.instruments = presets, instruments
            sf.samples, sf.new_sample_data = samples, new_data
            return sf, preset, self.fluid.available
        dirty = bool(self.session and self.session.dirty)
        return self.sf, self.current_preset, \
            self.fluid.available and not dirty

    # ---------- 采样导出 / WAV 导入 ----------
    def _export_sample(self):
        row = self.sample_list.currentRow()
        if not self.sf or row < 0:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, tr("dlg_export_sample"), sample_filename(self.sf, row),
            tr("filter_wav"))
        if not path:
            return
        if not path.lower().endswith(".wav"):
            path += ".wav"
        try:
            export_sample_wav(self.sf, row, path)
        except Exception as exc:
            QMessageBox.warning(self, tr("export_failed"), str(exc))
            return
        self._update_status(tr("sample_exported", path=path))

    def _export_samples_batch(self):
        if not self.sf:
            return
        selected = sorted({item.row() for item in
                           self.sample_list.selectedIndexes()})
        indices = selected if len(selected) > 1 else \
            list(range(len(self.sf.samples)))
        out_dir = QFileDialog.getExistingDirectory(
            self, tr("dlg_pick_sample_folder"))
        if not out_dir:
            return
        try:
            written = export_samples_batch(self.sf, indices, out_dir)
        except Exception as exc:
            QMessageBox.warning(self, tr("export_failed"), str(exc))
            return
        self._update_status(tr("samples_exported", n=len(written),
                               path=out_dir))

    def _import_wav(self):
        if not self.sf:
            self._update_status(tr("select_preset_first"))
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self, tr("dlg_import_wav"), "", tr("filter_wav"))
        if not paths:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("dlg_import_wav"))
        form = QFormLayout(dialog)
        form.addRow(QLabel(tr("import_wav_settings")))
        bank_spin = QSpinBox()
        bank_spin.setRange(0, 65535)
        key_lo = QSpinBox()
        key_lo.setRange(0, 127)
        key_hi = QSpinBox()
        key_hi.setRange(0, 127)
        key_hi.setValue(127)
        root_spin = QSpinBox()
        root_spin.setRange(0, 127)
        root_spin.setValue(60)
        loop_check = QCheckBox(tr("import_loop"))
        loop_check.setChecked(True)
        form.addRow(tr("import_bank"), bank_spin)
        form.addRow(tr("import_key_lo"), key_lo)
        form.addRow(tr("import_key_hi"), key_hi)
        form.addRow(tr("import_root"), root_spin)
        form.addRow(loop_check)
        btns = QHBoxLayout()
        ok_btn = QPushButton(tr("btn_ok"))
        ok_btn.setObjectName("primary")
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn = QPushButton(tr("btn_cancel"))
        cancel_btn.clicked.connect(dialog.reject)
        btns.addStretch(1)
        btns.addWidget(cancel_btn)
        btns.addWidget(ok_btn)
        form.addRow(btns)
        if dialog.exec() != QDialog.Accepted:
            return
        names = []
        try:
            for path in paths:
                wav = parse_wav(path)
                preset = self.session.import_wav_preset(
                    wav, bank=bank_spin.value(),
                    key_lo=key_lo.value(), key_hi=key_hi.value(),
                    root_key=None if wav.get("root_key") is not None
                    else root_spin.value(),
                    use_loop=loop_check.isChecked())
                names.append(preset.name)
        except Exception as exc:
            QMessageBox.warning(self, tr("import_failed_wav"), str(exc))
            return
        self._after_edit()
        self._update_status(tr("import_done", n=len(names),
                               names=", ".join(names)))

    # ---------- 工具 ----------
    def _associate(self):
        if sys.platform != "win32":
            QMessageBox.information(self, tr("assoc_title"),
                                    tr("assoc_windows_only"))
            return
        import winreg
        exe = sys.executable
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                                  r"Software\Classes\.sf2") as key:
                winreg.SetValueEx(key, None, 0, winreg.REG_SZ, "SF2Reader.File")
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                                  r"Software\Classes\SF2Reader.File") as key:
                winreg.SetValueEx(key, None, 0, winreg.REG_SZ,
                                  "SoundFont (.sf2)")
            with winreg.CreateKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Classes\SF2Reader.File\DefaultIcon") as key:
                winreg.SetValueEx(key, None, 0, winreg.REG_SZ, f"{exe},0")
            with winreg.CreateKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Classes\SF2Reader.File\shell\open\command") as key:
                winreg.SetValueEx(key, None, 0, winreg.REG_SZ,
                                  f'"{exe}" "%1"')
            QMessageBox.information(self, tr("assoc_title"), tr("assoc_done"))
        except OSError as exc:
            QMessageBox.warning(self, tr("assoc_failed"), str(exc))

    def _connect_midi_keyboard(self):
        try:
            import mido
        except ImportError:
            QMessageBox.information(self, tr("midi_kb_title"),
                                    tr("midi_no_lib"))
            return
        names = mido.get_input_names()
        if not names:
            QMessageBox.information(self, tr("midi_kb_title"),
                                    tr("midi_no_device"))
            return
        name, ok = QInputDialog.getItem(
            self, tr("midi_pick_title"), tr("midi_pick_prompt"),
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
        self._update_status(tr("midi_connected", name=name))

    def _about(self):
        fluid_state = tr("fluid_on") if self.fluid.available else tr("fluid_off")
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("about_title"))
        dialog.resize(460, 420)
        layout = QVBoxLayout(dialog)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setHtml(tr("about_html", version=__version__,
                           fluid=fluid_state))
        layout.addWidget(browser)
        close_btn = QPushButton(tr("btn_close"))
        close_btn.clicked.connect(dialog.accept)
        layout.addWidget(close_btn)
        dialog.exec()

    def closeEvent(self, event):
        if self.session and self.session.dirty:
            answer = QMessageBox.question(
                self, tr("unsaved_title"), tr("unsaved_msg"),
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
