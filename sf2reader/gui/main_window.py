"""主窗口：简洁但精致 —— 暖白底、黄铜色点缀、细边框、统一间距。
窗口边框/标题栏用系统原生（Windows 上 DWM 颜色随主题，见 win_native）。"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile

from PySide6.QtCore import QEvent, QLocale, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QActionGroup, QBrush, QColor, QFont,
                           QGuiApplication, QIcon, QKeySequence)
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDockWidget,
    QFileDialog, QFormLayout, QFrame, QHBoxLayout, QHeaderView,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QSlider, QScrollArea,
    QApplication,
    QSpinBox, QSplitter, QStatusBar, QTextBrowser, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .. import __version__
from ..i18n import LANGUAGES, detect_language, set_language, tr
from ..edit import EditSession
from ..export import batch_export, export_file
from ..midi import parse_midi_file, write_midi_file
from ..model import GEN_COARSE_TUNE, GEN_SAMPLE_ID
from ..units import (effective_generators, format_centibels, format_pan,
                     format_timecents, note_name)
from ..parser import SoundFont
from ..synth import note_cache
from ..wav_io import (export_sample_wav, export_samples_batch, parse_wav,
                      sample_filename)
from ..writer import save_soundfont
from .audio import AudioEngine
from .controls import (ROLE_BANK, ROLE_ROW, ROLE_UID, Button as QPushButton,
                       FadeStack, PresetDelegate, Segmented, SmoothScroll,
                       fade_in)
from . import win_native
from .theme import build_style, palette, set_theme
from .workers import run_background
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


_EDITED_FONT_LIMIT = 150 * 1024 * 1024   # 超过就不为 FluidSynth 生成编辑副本


class MainWindow(QMainWindow):
    midi_message = Signal(int, int)     # 键, 力度（0 = 松开）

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
        self.mica = bool(self.settings.value("mica_backdrop", False))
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
        self.engine = AudioEngine(self)
        self.fluid = self.engine.fluid
        self._edited_rev = None
        self._edited_scheduling = None
        self._edit_copy_dir = tempfile.TemporaryDirectory(prefix="sf2reader-")
        self._midi_in = None
        self.midi_message.connect(self._on_midi)
        self.mode = "view"        # view=查看器 / edit=编辑器
        self.ab_mode = "edited"   # A=original / B=edited
        self.favorites = set()    # {(bank, patch)} 当前文件
        self._collapsed_banks = set()
        self._demo_timers = []
        self._sample_slot = None
        self._playhead_timer = QTimer(self)
        self._playhead_timer.setInterval(16)
        self._playhead_timer.timeout.connect(self._tick_playhead)

        self._build_menu()
        self._build_ui()
        self._build_history_dock()
        self.setStatusBar(QStatusBar())
        self._update_status(tr("status_drop_hint"))
        self.engine.roll_position.connect(self.roll.set_playhead)
        QApplication.instance().installEventFilter(self)
        self._apply_mode()
        # 窗口位置/大小/最大化状态持久化
        geometry = self.settings.value("window_geometry")
        if geometry:
            self.restoreGeometry(geometry)
        state = self.settings.value("window_state")
        if state:
            self.restoreState(state)
        win_native.update_jump_list(self._recent_files())
        if initial_path:
            self.open_file(initial_path)

    def showEvent(self, event):
        super().showEvent(event)
        # 原生标题栏颜色与主题同步（非 Windows 自动 no-op）
        win_native.apply_window_theme(
            self, palette(), self._theme_is_dark(), self.mica)

    def _theme_is_dark(self):
        if self.theme_mode == "dark":
            return True
        if self.theme_mode == "light":
            return False
        return self._system_is_dark()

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
        if getattr(self, "mica", None) is not None:
            win_native.apply_window_theme(self, pal, name == "dark",
                                         self.mica)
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
                ("act_new_blank", QKeySequence.New, self._new_blank),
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
        self.mica_action = QAction(tr("mica_backdrop"), self)
        self.mica_action.setCheckable(True)
        self.mica_action.setChecked(self.mica)
        self.mica_action.setEnabled(win_native.available())
        self.mica_action.triggered.connect(self._set_mica)
        menu_view.addAction(self.mica_action)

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

    def _set_mica(self, on):
        self.mica = bool(on)
        self.settings.setValue("mica_backdrop", self.mica)
        self.settings.sync()
        self._apply_theme()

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
            self.file_label.setText(
                os.path.basename(self.sf.path) if self.sf.path
                else tr("untitled_library"))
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
        for key, btn in self.preset_btns.items():
            btn.setText(tr(key))
        self.tab_bar.set_labels([tr("tab_detail"), tr("tab_samples"),
                                 tr("tab_roll")])
        self.mode_switch.set_labels([tr("mode_view"), tr("mode_edit")])
        self.undo_btn.setText(tr("act_undo"))
        self.redo_btn.setText(tr("act_redo"))
        self.save_as_btn.setText(tr("btn_save_as_dots"))
        self._stop_demo()
        self.demo_btn.setText(tr("play_demo"))
        self._refresh_viewer()
        self.vel_label.setText(tr("velocity"))
        self.piano_hint.setText(tr("piano_hint"))
        self.detail_tree.setHeaderLabels([tr("col_item"), tr("col_value")])
        self.edit_zone_btn.setText(tr("edit_zone_btn"))
        self.play_sample_btn.setText(tr("play_sample"))
        self.edit_sample_btn.setText(tr("edit_sample_btn"))
        self._refresh_roll_button()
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
        self.mica_action.setText(tr("mica_backdrop"))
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
        self.dirty_label = QLabel()
        self.dirty_label.setStyleSheet("color: #c0763a;")
        header.addWidget(self.dirty_label)
        self.undo_btn = QPushButton(tr("act_undo"))
        self.undo_btn.clicked.connect(self._undo)
        self.redo_btn = QPushButton(tr("act_redo"))
        self.redo_btn.clicked.connect(self._redo)
        self.save_as_btn = QPushButton(tr("btn_save_as_dots"))
        self.save_as_btn.clicked.connect(self._save_as)
        for button in (self.undo_btn, self.redo_btn, self.save_as_btn):
            header.addWidget(button)
        self.mode_switch = Segmented([tr("mode_view"), tr("mode_edit")])
        self.mode_switch.changed.connect(
            lambda i: self.set_mode("edit" if i else "view"))
        header.addWidget(self.mode_switch)
        self.open_btn = QPushButton(tr("open_sf2"))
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
        self.preset_tree.setObjectName("presets")
        self.preset_tree.setColumnCount(1)
        self.preset_tree.setHeaderHidden(True)
        self.preset_tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.preset_tree.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.preset_tree.setRootIsDecorated(False)
        self.preset_tree.setIndentation(0)
        self.preset_tree.setAnimated(True)
        self.preset_tree.setMouseTracking(True)
        self.preset_tree.setItemDelegate(PresetDelegate(self.preset_tree))
        SmoothScroll(self.preset_tree)
        self.preset_tree.itemSelectionChanged.connect(self._on_preset_selected)
        self.preset_tree.itemClicked.connect(
            lambda item: item.data(0, ROLE_UID) is None
            and item.setExpanded(not item.isExpanded()))
        self.preset_tree.itemCollapsed.connect(
            lambda item: self._collapsed_banks.add(item.data(0, ROLE_BANK)))
        self.preset_tree.itemExpanded.connect(
            lambda item: self._collapsed_banks.discard(item.data(0, ROLE_BANK)))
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
        self.preset_edit_row = QWidget()
        self.preset_edit_row.setLayout(preset_btns)
        preset_btns.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self.preset_edit_row)
        fav_row = QHBoxLayout()
        self.fav_only_check = QCheckBox(tr("fav_only"))
        self.fav_only_check.toggled.connect(self._refresh_preset_table)
        self.fav_btn = QPushButton(tr("btn_favorite"))
        self.fav_btn.clicked.connect(self._toggle_favorite)
        self.import_wav_btn = QPushButton(tr("btn_import_wav"))
        self.import_wav_btn.clicked.connect(self._import_wav)
        fav_row.addWidget(self.fav_only_check)
        fav_row.addWidget(self.fav_btn)
        fav_row.addStretch(1)
        fav_row.addWidget(self.import_wav_btn)
        left_layout.addLayout(fav_row)
        splitter.addWidget(_card(left_layout))

        # 右：查看器卡片 / 编辑器标签页
        self.tabs = FadeStack()
        self.tabs.addWidget(self._build_detail_tab())
        self.tabs.addWidget(self._build_sample_tab())
        self.tabs.addWidget(self._build_roll_tab())
        editor_layout = QVBoxLayout()
        editor_layout.setContentsMargins(8, 8, 8, 4)
        self.tab_bar = Segmented([tr("tab_detail"), tr("tab_samples"),
                                  tr("tab_roll")])
        self.tab_bar.changed.connect(self.tabs.setCurrentIndex)
        editor_layout.addWidget(self.tab_bar, 0, Qt.AlignLeft)
        editor_layout.addWidget(self.tabs, 1)
        self.right_stack = FadeStack()
        self.right_stack.addWidget(self._build_viewer())
        self.right_stack.addWidget(_card(editor_layout))
        splitter.addWidget(self.right_stack)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([430, 720])
        splitter.setChildrenCollapsible(False)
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
        self.bend_slider.setStyleSheet("QSlider::sub-page:horizontal{background:transparent}")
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
        SmoothScroll(self.detail_tree)
        self.detail_tree.itemDoubleClicked.connect(
            lambda item, _col: item.data(0, Qt.UserRole) and self._edit_zone())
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

    def _build_viewer(self):
        """查看器右侧：只读的音色名片。"""
        layout = QVBoxLayout()
        layout.setContentsMargins(36, 30, 36, 30)
        layout.setSpacing(14)
        self.viewer_name = QLabel()
        self.viewer_name.setObjectName("hero")
        self.viewer_name.setWordWrap(True)
        self.viewer_meta = QLabel()
        self.viewer_meta.setObjectName("muted")
        self.viewer_inst = QLabel()
        self.viewer_inst.setObjectName("muted")
        self.viewer_inst.setWordWrap(True)
        layout.addStretch(1)
        for label in (self.viewer_name, self.viewer_meta, self.viewer_inst):
            label.setAlignment(Qt.AlignCenter)
            layout.addWidget(label)
        row = QHBoxLayout()
        self.demo_btn = QPushButton(tr("play_demo"))
        self.demo_btn.setObjectName("primary")
        self.demo_btn.clicked.connect(self._toggle_demo)
        row.addStretch(1)
        row.addWidget(self.demo_btn)
        row.addStretch(1)
        layout.addSpacing(8)
        layout.addLayout(row)
        layout.addStretch(1)
        self.viewer_card = _card(layout)
        return self.viewer_card

    def _refresh_viewer(self):
        preset = self.current_preset
        self.demo_btn.setEnabled(bool(self.sf and preset))
        if not self.sf or not preset:
            self.viewer_name.setText(
                tr("viewer_pick" if self.sf else "viewer_no_file"))
            self.viewer_meta.setText("")
            self.viewer_inst.setText("")
            return
        lo, hi = self.sf.preset_key_range(preset)
        self.viewer_name.setText(preset.name)
        self.viewer_meta.setText(tr(
            "viewer_meta", bank=preset.bank, patch=preset.patch,
            lo=lo, hi=hi))
        names = self.sf.preset_instrument_names(preset)
        self.viewer_inst.setText(tr(
            "viewer_instruments",
            names="、".join(names[:6]) + ("…" if len(names) > 6 else "")))

    # ---------- 查看 / 编辑 ----------
    def set_mode(self, mode: str):
        if mode == "edit" and not self.sf:
            mode = "view"
            self._update_status(tr("status_drop_hint"))
        self.mode = mode
        if mode == "edit":
            # 查看模式下懒加载的详情/采样列表，进编辑器时补建
            if getattr(self, "_detail_dirty", False):
                self._refresh_detail()
            if getattr(self, "_samples_dirty", False):
                self._refresh_sample_list()
        self._stop_demo()
        self.engine.stop_roll()
        self._refresh_roll_button()
        if mode == "view" and self.ab_mode != "edited":
            self._set_ab_mode("edited")
        self._apply_mode()

    def _apply_mode(self):
        editing = self.mode == "edit"
        self.mode_switch.set_index(int(editing))
        self.right_stack.setCurrentIndex(int(editing))
        for widget in (self.preset_edit_row, self.import_wav_btn, self.ab_label,
                       self.ab_original_btn, self.ab_edited_btn,
                       self.bend_label, self.bend_slider, self.piano_hint,
                       self.undo_btn, self.redo_btn, self.save_as_btn):
            was_hidden = widget.isHidden()
            widget.setVisible(editing)
            if editing and was_hidden and self.isVisible():
                fade_in(widget)
        self.menus["edit"].menuAction().setVisible(editing)
        for key in ("act_save", "act_save_as"):
            self.actions[key].setEnabled(
                bool(self.sf and (editing or self.session.dirty)))
        self.actions["act_import_wav"].setEnabled(editing)
        if not editing:
            self.history_dock.hide()
        self._refresh_title()

    def _confirm_discard(self) -> bool:
        """有未保存修改时询问；返回 True 表示可以继续。"""
        if not (self.session and self.session.dirty):
            return True
        box = QMessageBox(self)
        box.setWindowTitle(tr("unsaved_title"))
        box.setText(tr("unsaved_keep"))
        save = box.addButton(tr("btn_save_as_dots"), QMessageBox.AcceptRole)
        discard = box.addButton(tr("btn_discard"), QMessageBox.DestructiveRole)
        box.addButton(tr("btn_cancel"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is save:
            self._save_as()
            return not self.session.dirty
        return box.clickedButton() is discard

    # ---------- 示例乐句 ----------
    def _toggle_demo(self):
        if self._demo_timers:
            self._stop_demo()
            return
        preset = self.current_preset
        if not self.sf or not preset:
            return
        lo, hi = self.sf.preset_key_range(preset)
        if preset.bank >= 128:      # 鼓组：一小节节奏
            keys = [36, 42, 38, 42, 36, 36, 38, 46]
            notes = [(i * 0.25, k, 0.2) for i, k in enumerate(keys)]
        else:                       # 旋律：分解和弦 + 和弦，移到有声音的音区
            root = 60
            while root + 12 > hi and root - 12 >= lo:
                root -= 12
            while root < lo and root + 12 <= hi:
                root += 12
            notes = [(i * 0.22, root + k, 0.3)
                     for i, k in enumerate((0, 4, 7, 12, 7, 4))]
            notes += [(1.4, root + k, 1.1) for k in (0, 4, 7)]

        def later(sec, fn):
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(fn)
            timer.start(int(sec * 1000))
            self._demo_timers.append(timer)

        for start, key, dur in notes:
            later(start, lambda k=key: self._note_on(k))
            later(start, lambda k=key: self.piano.press(k, emit=False))
            later(start + dur, lambda k=key: self._note_off(k))
            later(start + dur, lambda k=key: self.piano.release(k, emit=False))
        later(max(t + d for t, _k, d in notes) + 0.1, self._stop_demo)
        self.demo_btn.setText(tr("stop_demo"))

    def _stop_demo(self):
        if not self._demo_timers:
            return
        for timer in self._demo_timers:
            timer.stop()
            timer.deleteLater()
        self._demo_timers = []
        for key in list(self.piano.pressed):
            self.piano.release(key, emit=False)
            self._note_off(key)
        self.demo_btn.setText(tr("play_demo"))

    def _build_sample_tab(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        self.sample_list = QListWidget()
        self.sample_list.setSelectionMode(
            QAbstractItemView.ExtendedSelection)
        self.sample_list.currentRowChanged.connect(self._on_sample_selected)
        SmoothScroll(self.sample_list)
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
            lambda v: (setattr(self.roll, "bpm", float(v)),
                       self._restart_roll()))
        self.loop_label = QLabel(tr("loop_beats"))
        self.loop_label.setObjectName("muted")
        self.loop_spin = QSpinBox()
        self.loop_spin.setRange(1, 4096)
        self.loop_spin.setValue(8)
        self.loop_spin.valueChanged.connect(
            lambda v: (setattr(self.roll, "loop_beats", float(v)), self.roll.update(),
                       self._restart_roll()))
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
        self.roll.note_preview.connect(self._preview_note)
        self.roll.notes_changed.connect(self._roll_changed)
        scroll = QScrollArea()
        scroll.setWidget(self.roll)
        SmoothScroll(scroll)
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
        dirty = bool(self.session and self.session.dirty)
        if self.sf and self.sf.path:
            name = os.path.basename(self.sf.path)
        elif self.sf:
            name = tr("untitled_library")
        else:
            name = ""
        self.setWindowTitle(
            f"{tr('app_name')} — {name}{' *' if dirty else ''}" if name
            else tr("app_name"))
        self.dirty_label.setText(tr("unsaved_badge") if dirty else "")
        editing = self.mode == "edit"
        can_undo = bool(editing and self.session and self.session.can_undo)
        can_redo = bool(editing and self.session and self.session.can_redo)
        self.action_undo.setEnabled(can_undo)
        self.action_redo.setEnabled(can_redo)
        self.undo_btn.setEnabled(can_undo)
        self.redo_btn.setEnabled(can_redo)
        for key in ("act_save", "act_save_as"):
            self.actions[key].setEnabled(bool(self.sf and (editing or dirty)))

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
        """后台解析（进度条 + 可取消），UI 线程不卡。"""
        if not self._confirm_discard():
            return
        self._stop_demo()
        self.engine.panic()
        self._refresh_roll_button()
        fluid = self.fluid

        def work(progress, cancel):
            sf = SoundFont(
                path,
                progress=lambda frac: progress(frac * 0.85),
                cancel=cancel)
            if not sf.presets:
                return sf, None
            session = EditSession(sf)
            if fluid.available:
                progress(0.9, tr("task_opening",
                                 name=os.path.basename(path)))
                fluid.unload()
                fluid.load(sf.path, "original")
            if cancel():
                sf.close()
                raise InterruptedError("cancelled")
            progress(1.0)
            return sf, session

        result, error = run_background(
            self, tr("task_opening", name=os.path.basename(path)), work,
            cancellable=True)
        if error is not None:
            if isinstance(error, InterruptedError):
                self._update_status(tr("task_cancelled"))
                self._reload_fluid_original()
            else:
                QMessageBox.warning(self, tr("open_failed"),
                                    tr("open_failed_msg", error=error))
            return
        sf, session = result
        if not sf.presets:      # 读不出任何音色：保留当前文件
            sf.close()
            QMessageBox.warning(self, tr("open_failed"), tr(
                "open_failed_msg", error="; ".join(sf.warnings[:3])))
            return
        self._adopt_sf(sf, session, mode="view")
        self._remember_recent(path)
        if sf.warnings:
            self._update_status(tr("opened_with_warnings",
                                   warnings="; ".join(sf.warnings[:3])))
        else:
            self._update_status(tr("opened", name=os.path.basename(path)))

    def _reload_fluid_original(self):
        """取消打开后 FluidSynth 里可能已卸载旧库，补回当前文件。"""
        if (self.fluid.available and self.sf and self.sf.path
                and "original" not in self.fluid.fonts):
            self.fluid.load(self.sf.path, "original")

    def _new_blank(self):
        """文件 → 新建空白音色库：内存创建，进编辑器，导入 WAV 后另存。"""
        if not self._confirm_discard():
            return
        self._stop_demo()
        self.engine.panic()
        self._refresh_roll_button()
        sf = SoundFont.blank(tr("untitled_library"))
        session = EditSession(sf)
        session.mark_unsaved()
        self.fluid.unload()
        self._adopt_sf(sf, session, mode="edit")
        self._update_status(tr("blank_created"))

    def _adopt_sf(self, sf, session, mode="view"):
        self.piano.release_all()
        self.piano.set_sounding_range(0, 127)
        if self.sf:
            self.sf.close()
        self.sf = sf
        self.session = session
        self.current_preset = None
        self.ab_mode = "edited"
        self.ab_original_btn.setChecked(False)
        self.ab_edited_btn.setChecked(True)
        self.waveform.set_sample(None)
        self.file_label.setText(
            os.path.basename(sf.path) if sf.path else tr("untitled_library"))
        note_cache.clear()
        self._edited_rev = None
        self._refresh_info_label()
        self._load_favorites()
        self.search_edit.clear()
        self._collapsed_banks.clear()
        self._refresh_preset_table()
        self._refresh_sample_list()
        self._refresh_detail()
        self.set_mode(mode)
        self._select_first()
        self._refresh_history()
        self._refresh_title()

    def _select_first(self):
        group = self.preset_tree.topLevelItem(0)
        if group and group.childCount():
            self.preset_tree.setCurrentItem(group.child(0))
        else:
            self._refresh_viewer()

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
            ranges = self.sf.preset_key_ranges(presets)
            presets.sort(key=lambda p: ranges[p.uid])
        return presets

    def _refresh_preset_table(self):
        presets = self._visible_presets()
        self._visible = presets
        searching = bool(self.search_edit.text().strip()) or \
            self.fav_only_check.isChecked()
        groups = {}
        for preset in presets:
            groups.setdefault(preset.bank, []).append(preset)
        current_id = self.current_preset.uid if self.current_preset else None
        ranges = self.sf.preset_key_ranges(presets) if self.sf else {}
        scroll = self.preset_tree.verticalScrollBar().value()
        self.preset_tree.blockSignals(True)
        self.preset_tree.clear()
        for bank in sorted(groups):
            members = groups[bank]
            if bank == 0:
                label = tr("bank_melodic", bank=bank, n=len(members))
            elif bank >= 128:
                label = tr("bank_drums", bank=bank, n=len(members))
            else:
                label = tr("bank_other", bank=bank, n=len(members))
            group_item = QTreeWidgetItem([label])
            group_item.setData(0, ROLE_BANK, bank)
            group_item.setFlags(Qt.ItemIsEnabled)
            self.preset_tree.addTopLevelItem(group_item)
            for preset in members:
                lo, hi = ranges[preset.uid]
                item = QTreeWidgetItem()
                item.setData(0, ROLE_UID, preset.uid)
                item.setData(0, ROLE_ROW, (
                    preset.patch, preset.name,
                    f"{lo}–{hi}",
                    (preset.bank, preset.patch) in self.favorites))
                group_item.addChild(item)
            group_item.setExpanded(searching or bank not in self._collapsed_banks)
            for i, preset in enumerate(members):
                if preset.uid == current_id:
                    self.preset_tree.setCurrentItem(group_item.child(i))
        self.preset_tree.verticalScrollBar().setValue(scroll)
        self.preset_tree.blockSignals(False)

    def _selected_preset(self):
        item = self.preset_tree.currentItem()
        if item is not None:
            pid = item.data(0, ROLE_UID)
            if pid is not None:
                for preset in getattr(self, "_visible", []):
                    if preset.uid == pid:
                        return preset
        return self.current_preset

    def _on_preset_selected(self):
        preset = self._selected_preset()
        if preset is None or not self.sf:
            return
        changed = preset is not self.current_preset
        if changed:
            self._stop_demo()
        self.current_preset = preset
        lo, hi = self.sf.preset_key_range(preset)
        self.piano.set_sounding_range(lo, hi)
        self._refresh_detail()
        self._refresh_viewer()
        self._refresh_fav_button()
        self._restart_roll()
        if changed and "original" not in self.fluid.fonts:
            self.engine.prewarm(self.sf, preset, self.velocity)
        if changed and self.isVisible() and self.mode == "view":
            fade_in(self.viewer_card, 180)
        self._update_status(tr("preset_status", name=preset.name,
                               bank=preset.bank, patch=preset.patch,
                               lo=lo, hi=hi))

    def _refresh_detail(self):
        if getattr(self, "mode", "view") != "edit":
            self._detail_dirty = True
            return
        self._detail_dirty = False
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
                zitem.addChild(QTreeWidgetItem([g.describe(self.sf), ""]))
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
                        iz_item.addChild(QTreeWidgetItem(
                            [g.describe(self.sf), ""]))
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
        if getattr(self, "mode", "view") != "edit":
            self._samples_dirty = True
            return
        self._samples_dirty = False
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
        sh = self.sf.samples[row]
        length, rate = sh.length, sh.sample_rate or 44100

        def started(slot, seq):
            self._sample_slot = (slot, seq, length, rate)
            self.waveform.set_playhead(0)
            self._playhead_timer.start()

        self.engine.play_sample(self.sf, row, started)

    def _tick_playhead(self):
        if self._sample_slot is not None:
            slot, seq, length, rate = self._sample_slot
            player = slot["player"]
            if slot["seq"] == seq and \
                    player.playbackState() == QMediaPlayer.PlayingState:
                self.waveform.set_playhead(
                    min(int(player.position() / 1000.0 * rate), length))
                return
        self._playhead_timer.stop()
        self.waveform.set_playhead(None)
        self._sample_slot = None

    # ---------- 试音 ----------
    def _note_on(self, key: int, vel: int = None):
        if not self.sf or not self.current_preset:
            self._update_status(tr("select_preset_first"))
            return
        ctx = self._audition()
        if ctx[1] is not None:
            self.engine.note_on(ctx, key, self.velocity if vel is None else vel)

    def _preview_note(self, key: int, vel: int):
        self._note_on(key, vel)
        QTimer.singleShot(350, lambda: self._note_off(key))

    def _note_off(self, key: int):
        self.engine.note_off(key)

    def _set_sustain_latched(self, on):
        self.engine.set_pedal("button", on)

    def _set_bend(self, value):
        # 滑杆 -100..100 -> ±2 半音
        self.engine.set_bend(value / 50.0)

    def eventFilter(self, obj, event):
        """电脑键盘弹奏：在控件处理之前拦下，列表不会抢走字母和空格。"""
        kind = event.type()
        if kind == QEvent.WindowDeactivate and obj is self:
            self.piano.release_all()
            self.engine.set_pedal("space", False)
        if kind not in (QEvent.KeyPress, QEvent.KeyRelease):
            return False
        focus = QApplication.focusWidget()
        if (not self.isActiveWindow() or QApplication.activeModalWidget()
                or QApplication.activePopupWidget()
                or isinstance(focus, QLineEdit)
                or event.modifiers() & (Qt.ControlModifier | Qt.AltModifier
                                        | Qt.MetaModifier)):
            return False
        down = kind == QEvent.KeyPress
        if event.key() == Qt.Key_Space:
            if not event.isAutoRepeat():
                self.engine.set_pedal("space", down)
                self.sustain_btn.blockSignals(True)   # 只显示，不锁定
                self.sustain_btn.setChecked(
                    down or "button" in self.engine._pedals)
                self.sustain_btn.blockSignals(False)
            return True
        key = KEY_MAP.get(event.text().lower())
        if key is None:
            return False
        if not event.isAutoRepeat():
            (self.piano.press if down else self.piano.release)(key)
        return True

    # ---------- 钢琴卷帘 ----------
    def _roll_state(self):
        length = self.roll.loop_beats * 60.0 / self.roll.bpm
        return self._audition(), self.roll.notes_seconds(), length

    def _refresh_roll_button(self):
        self.roll_play_btn.setText(
            tr("roll_stop" if self.engine.rolling else "roll_play"))

    def _toggle_roll(self):
        if self.engine.rolling:
            self.engine.stop_roll()
        elif not self.sf or not self.current_preset:
            self._update_status(tr("select_preset_first"))
        else:
            self.engine.start_roll(self._roll_state)
        self._refresh_roll_button()

    def _restart_roll(self):
        if self.engine.rolling and self.current_preset:
            self.engine.start_roll(self._roll_state)

    def _roll_changed(self):
        # FluidSynth 逐音发送，改动即时生效；内置合成要重新渲染
        if self.engine.rolling and not self._audition()[2]:
            if not hasattr(self, "_rerender"):
                self._rerender = QTimer(self)
                self._rerender.setSingleShot(True)
                self._rerender.timeout.connect(self._restart_roll)
            self._rerender.start(300)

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
        self.roll.notes_changed.emit()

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
        self._stop_demo()
        self.engine.panic()
        self._refresh_roll_button()
        # 撤销/历史跳转恢复的是快照副本，按 uid 重新绑定当前预设
        old = self.current_preset
        self.current_preset = None
        if self.sf and old is not None:
            self.current_preset = next(
                (p for p in self.sf.presets if p.uid == old.uid), None)
        self.waveform.set_sample(None)
        self._refresh_preset_table()
        self._refresh_sample_list()
        self._refresh_detail()
        self._refresh_info_label()
        self._refresh_title()
        self._refresh_history()
        if self.current_preset:
            self.piano.set_sounding_range(
                *self.sf.preset_key_range(self.current_preset))
            self._refresh_viewer()
        else:
            self._select_first()
        self._schedule_edited_copy()

    def _schedule_edited_copy(self):
        """FluidSynth 用的编辑后副本在后台生成（大库保存不卡 UI）。"""
        if (not self.fluid.available or not self.sf or not self.session
                or self.session.revision == 0
                or self._edited_rev == self.session.revision
                or self.sf.file_size > _EDITED_FONT_LIMIT
                or getattr(self, "_edited_scheduling", None)
                == self.session.revision):
            return
        rev = self.session.revision
        self._edited_scheduling = rev
        # 模型快照副本：后台保存期间用户继续编辑也不串
        from array import array as _array
        sf = copy.copy(self.sf)
        sf.presets = [p.clone() for p in self.sf.presets]
        sf.instruments = [i.clone() for i in self.sf.instruments]
        sf.samples = [s.clone() for s in self.sf.samples]
        sf.new_sample_data = {k: _array("h", v) for k, v in
                              self.sf.new_sample_data.items()}
        path = os.path.join(self._edit_copy_dir.name, f"edited-{rev}.sf2")

        def work():
            save_soundfont(sf, path)
            return path

        def done(result):
            self._edited_scheduling = None
            if not result:
                return
            try:
                if (self.session and self.session.revision == rev
                        and self.fluid.load(result, "edited")):
                    self._edited_rev = rev
            finally:
                try:
                    os.unlink(result)   # FluidSynth 已整个读入内存
                except OSError:
                    pass

        self.engine._render(work, done)

    def _undo(self):
        if self.mode == "edit" and self.session and self.session.undo():
            self._after_edit()
            self._update_status(tr("undone"))

    def _redo(self):
        if self.mode == "edit" and self.session and self.session.redo():
            self._after_edit()
            self._update_status(tr("redone"))

    def _preset_context_menu(self, pos):
        if self.mode != "edit" or self.preset_tree.itemAt(pos) is None:
            return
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
        name, bank, patch = (name_edit.text(), bank_spin.value(),
                             patch_spin.value())
        if (name, bank, patch) == (preset.name, preset.bank, preset.patch):
            return
        dup = None
        with self.session.group(tr("hist_rename_preset", name=name)):
            preset.name = name
            if (bank, patch) != (preset.bank, preset.patch):
                dup = self.session.set_preset_bank_patch(preset, bank, patch)
        if dup is not None:
            QMessageBox.warning(
                self, tr("dup_title"),
                tr("dup_msg", bank=bank_spin.value(),
                   patch=patch_spin.value(), name=dup.name))
        self._after_edit()

    def _copy_preset(self):
        preset = self._selected_preset()
        if preset:
            self.current_preset = self.session.copy_preset(preset)
            self._after_edit()

    def _delete_preset(self):
        preset = self._selected_preset()
        if not preset or len(self.sf.presets) <= 1:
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
            self.current_preset = self.session.new_preset(name=name)
            self._after_edit()

    def _edit_zone(self):
        if self.mode != "edit":
            return
        item = self.detail_tree.currentItem()
        data = item.data(0, Qt.UserRole) if item else None
        if not data:
            QMessageBox.information(self, tr("edit_zone_title"),
                                    tr("edit_zone_pick"))
            return
        inst_idx, zone_idx = data
        instrument = self.sf.instruments[inst_idx]
        zone = instrument.zones[zone_idx]
        from ..model import (GEN_ATTACK_VOL_ENV, GEN_DECAY_VOL_ENV,
                             GEN_FINE_TUNE, GEN_INITIAL_ATTENUATION,
                             GEN_KEY_RANGE, GEN_OVERRIDING_ROOT_KEY, GEN_PAN,
                             GEN_RELEASE_VOL_ENV, GEN_SUSTAIN_VOL_ENV,
                             GEN_VEL_RANGE)
        # 有效值：全局区域继承已解析，来源逐项标明
        eff = effective_generators(instrument.zones, zone, GEN_SAMPLE_ID)

        def eff_amount(oper):
            return eff[oper][0]

        def eff_source(oper):
            return eff[oper][1]

        dialog = QDialog(self)
        dialog.setWindowTitle(tr("dlg_edit_zone"))
        form = QFormLayout(dialog)
        hint = QLabel(tr("zone_effective_hint"))
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        form.addRow(hint)

        def spin(lo, hi, value):
            s = QSpinBox()
            s.setRange(lo, hi)
            s.setValue(value)
            return s

        key_amount = eff_amount(GEN_KEY_RANGE)
        vel_amount = eff_amount(GEN_VEL_RANGE)
        fields = {
            "key_lo": spin(0, 127, key_amount & 0xFF),
            "key_hi": spin(0, 127, (key_amount >> 8) & 0xFF),
            "vel_lo": spin(0, 127, vel_amount & 0xFF),
            "vel_hi": spin(0, 127, (vel_amount >> 8) & 0xFF),
            "root": spin(-1, 127, eff_amount(GEN_OVERRIDING_ROOT_KEY)),
            "fine": spin(-99, 99, eff_amount(GEN_FINE_TUNE)),
            "coarse": spin(-120, 120, eff_amount(GEN_COARSE_TUNE)),
            "atten": spin(0, 1440, eff_amount(GEN_INITIAL_ATTENUATION)),
            "pan": spin(-500, 500, eff_amount(GEN_PAN)),
            "attack": spin(-12000, 8000, eff_amount(GEN_ATTACK_VOL_ENV)),
            "decay": spin(-12000, 8000, eff_amount(GEN_DECAY_VOL_ENV)),
            "sustain": spin(0, 1440, eff_amount(GEN_SUSTAIN_VOL_ENV)),
            "release": spin(-12000, 8000, eff_amount(GEN_RELEASE_VOL_ENV)),
        }
        field_oper = {
            "key_lo": GEN_KEY_RANGE, "key_hi": GEN_KEY_RANGE,
            "vel_lo": GEN_VEL_RANGE, "vel_hi": GEN_VEL_RANGE,
            "root": GEN_OVERRIDING_ROOT_KEY, "fine": GEN_FINE_TUNE,
            "coarse": GEN_COARSE_TUNE, "atten": GEN_INITIAL_ATTENUATION,
            "pan": GEN_PAN, "attack": GEN_ATTACK_VOL_ENV,
            "decay": GEN_DECAY_VOL_ENV, "sustain": GEN_SUSTAIN_VOL_ENV,
            "release": GEN_RELEASE_VOL_ENV,
        }
        human_fmt = {
            "key_lo": lambda v: note_name(v), "key_hi": lambda v: note_name(v),
            "root": lambda v: note_name(v) if v >= 0 else "—",
            "fine": lambda v: f"{v:+d}¢",
            "coarse": lambda v: f"{v:+d} st",
            "atten": format_centibels, "sustain": format_centibels,
            "pan": format_pan,
            "attack": format_timecents, "decay": format_timecents,
            "release": format_timecents,
        }
        pal = palette()
        source_style = {
            "own": f"color: {pal['accent_text']}; font-weight: 600;",
            "inherited": f"color: {pal['muted']}; font-style: italic;",
            "default": f"color: {pal['muted']};",
        }
        for key, field in fields.items():
            source = eff_source(field_oper[key])
            label = QLabel(f"{tr(f'zone_{key}')} "
                           f"({tr(f'zone_{source}')})")
            label.setStyleSheet(source_style[source])
            row = QHBoxLayout()
            row.addWidget(field)
            fmt = human_fmt.get(key)
            if fmt is not None:
                human = QLabel(fmt(field.value()))
                human.setObjectName("muted")
                human.setMinimumWidth(90)
                field.valueChanged.connect(
                    lambda v, h=human, f=fmt: h.setText(f(v)))
                row.addWidget(human)
            row.addStretch(1)
            form.addRow(label, row)
        before = {k: s.value() for k, s in fields.items()}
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
        # 只写改过的参数：未改的保留继承/默认，不用有效值覆盖全局区域
        changed = {k for k in v if v[k] != before[k]}
        if not changed:
            return
        session = self.session
        with session.group(tr("hist_zone_gen")):
            if changed & {"key_lo", "key_hi"}:
                session.set_zone_key_range(zone, v["key_lo"], v["key_hi"])
            if changed & {"vel_lo", "vel_hi"}:
                session.set_zone_vel_range(zone, v["vel_lo"], v["vel_hi"])
            if "root" in changed:
                session.set_zone_root_key(
                    zone, None if v["root"] < 0 else v["root"])
            if "fine" in changed:
                session.set_zone_fine_tune(zone, v["fine"])
            if "coarse" in changed:
                session.set_zone_coarse_tune(zone, v["coarse"])
            if "atten" in changed:
                session.set_zone_volume(zone, v["atten"])
            if "pan" in changed:
                session.set_zone_pan(zone, v["pan"])
            session.set_zone_envelope(zone, **{
                k: v[k] for k in ("attack", "decay", "sustain", "release")
                if k in changed})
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
        if self.mode != "edit" or not self.sf:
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
        if self.mode != "edit" or not self.sf or row < 0:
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
        before = [name_edit.text(), loop_start.value(), loop_end.value(),
                  pitch_spin.value(), corr_spin.value()]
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
        values = [name_edit.text(), loop_start.value(), loop_end.value(),
                  pitch_spin.value(), corr_spin.value()]
        if values == before:
            return
        with self.session.group(tr("hist_rename_sample", name=values[0])):
            if values[0] != before[0]:
                self.session.rename_sample(row, values[0])
            if values[1:3] != before[1:3]:
                self.session.set_sample_loop(row, values[1], values[2])
            if values[3:] != before[3:]:
                self.session.set_sample_original_pitch(row, values[3], values[4])
        self._after_edit()
        self.sample_list.setCurrentRow(row)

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
        sf, fluid = self.sf, self.fluid
        self._stop_demo()
        self.engine.panic()

        def work(progress, cancel):
            # 另存后就在新文件上继续工作，之后的"保存"不会覆盖原文件；
            # 覆盖已有文件时同样走备份规则
            save_soundfont(sf, path, backup=True, adopt=True,
                           progress=lambda frac: progress(frac),
                           cancel=cancel)
            if fluid.available and "original" not in fluid.fonts:
                fluid.load(sf.path, "original")
            return path

        _result, error = run_background(
            self, tr("task_saving", name=os.path.basename(path)), work,
            cancellable=True)
        if error is not None:
            if isinstance(error, InterruptedError):
                self._update_status(tr("task_cancelled"))
            else:
                QMessageBox.warning(self, tr("save_failed"), str(error))
            return
        self.session.mark_saved()
        self._edited_rev = None
        self.file_label.setText(os.path.basename(self.sf.path))
        self._refresh_info_label()
        self._save_favorites()
        self._remember_recent(self.sf.path)
        self._refresh_title()
        self._update_status(tr("saved_as", path=path))

    def _save_overwrite(self):
        if not self.sf:
            return
        if not self.sf.path:        # 空白库还没有文件，走另存为
            self._save_as()
            return
        if QMessageBox.question(
                self, tr("overwrite_title"),
                tr("overwrite_msg",
                   name=os.path.basename(self.sf.path))) != QMessageBox.Yes:
            return
        sf = self.sf
        self._stop_demo()
        self.engine.panic()

        def work(progress, cancel):
            save_soundfont(sf, sf.path, backup=True,
                           progress=lambda frac: progress(frac),
                           cancel=cancel)
            return sf.path

        _result, error = run_background(
            self, tr("task_saving", name=os.path.basename(sf.path)), work,
            cancellable=True)
        if error is not None:
            if isinstance(error, InterruptedError):
                self._update_status(tr("task_cancelled"))
            else:
                QMessageBox.warning(self, tr("save_failed"), str(error))
            return
        self.session.mark_saved()
        self._refresh_info_label()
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
        sf = self.sf
        self.engine.cancel_prewarm()

        def work(progress, cancel):
            progress(0.1)
            export_file(sf, path)
            progress(1.0)
            return path

        _result, error = run_background(self, tr("task_exporting"), work,
                                        cancellable=False)
        if error is not None:
            QMessageBox.warning(self, tr("export_failed"), str(error))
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
        self.engine.cancel_prewarm()

        def work(progress, cancel):
            return batch_export(
                input_dir, output_dir, fmt, recursive=True,
                progress=lambda done, total, name: progress(
                    done / total if total else 1.0,
                    tr("task_progress_files", done=done, total=total,
                       name=name)),
                cancel=cancel)

        result, error = run_background(self, tr("task_exporting"), work,
                                       cancellable=True)
        if error is not None:
            QMessageBox.warning(self, tr("export_failed"), str(error))
            return
        if result.get("cancelled"):
            self._update_status(tr("task_cancelled"))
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
        win_native.update_jump_list([])

    def _remember_recent(self, path):
        path = os.path.abspath(path)
        files = [f for f in self._recent_files() if f != path]
        files.insert(0, path)
        self.settings.setValue("recent_files", files[:10])
        self.settings.sync()
        self._refresh_recent_menu()
        win_native.update_jump_list(files[:10])

    def _load_favorites(self):
        self.favorites = set()
        if not self.sf or not self.sf.path:
            return
        try:
            all_favs = json.loads(
                self.settings.value("favorites_json", "{}") or "{}")
        except (ValueError, TypeError):
            all_favs = {}
        for bank, patch in all_favs.get(self.sf.path, []):
            self.favorites.add((int(bank), int(patch)))

    def _save_favorites(self):
        if not self.sf or not self.sf.path:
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
        self.engine.panic()
        self._refresh_roll_button()
        self.ab_mode = mode
        self.ab_original_btn.setChecked(mode == "original")
        self.ab_edited_btn.setChecked(mode == "edited")
        if mode == "edited":
            self._schedule_edited_copy()
        self._update_status(tr("ab_status_original" if mode == "original"
                               else "ab_status_edited"))

    def _audition(self):
        """返回 (sf, preset, font)。两侧用同一个合成引擎，A/B 才可比：
        font 是 FluidSynth 里的音色库名，None 表示用内置合成。"""
        cur = self.current_preset
        has_fluid = "original" in self.fluid.fonts
        if self.session is None:
            return self.sf, cur, None
        if self.ab_mode == "original":
            presets, instruments, samples, new_data = \
                self.session.original_snapshot()
            preset = next((p for p in presets if cur and p.uid == cur.uid),
                          None)
            sf = copy.copy(self.sf)
            sf.presets, sf.instruments = presets, instruments
            sf.samples, sf.new_sample_data = samples, new_data
            return sf, preset or cur, "original" if has_fluid and preset else None
        rev = self.session.revision
        if not has_fluid:
            return self.sf, cur, None
        if rev == 0:
            return self.sf, cur, "original"
        if self._edited_rev != rev:
            # 编辑副本在后台生成；就绪前先用内置合成，不卡第一次弹奏
            self._schedule_edited_copy()
            return self.sf, cur, None
        return self.sf, cur, "edited"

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
        sf = self.sf
        self.engine.cancel_prewarm()

        def work(progress, cancel):
            try:
                return export_samples_batch(
                    sf, indices, out_dir,
                    progress=lambda done, total, name: progress(
                        done / total if total else 1.0,
                        tr("task_progress_files", done=done, total=total,
                           name=name)),
                    cancel=cancel)
            except InterruptedError:
                return None

        written, error = run_background(self, tr("task_exporting"), work,
                                        cancellable=True)
        if error is not None:
            QMessageBox.warning(self, tr("export_failed"), str(error))
            return
        if written is None:
            self._update_status(tr("task_cancelled"))
            return
        self._update_status(tr("samples_exported", n=len(written),
                               path=out_dir))

    def _import_wav(self):
        if self.mode != "edit" or not self.sf:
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
            if names:
                self._after_edit()
            return
        self.current_preset = preset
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
        command = f'"{exe}" "%1"'
        if not getattr(sys, "frozen", False):   # 源码运行要带上入口脚本
            command = f'"{exe}" "{os.path.abspath(sys.argv[0])}" "%1"'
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
                                  command)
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

        def callback(msg):      # 在 MIDI 线程里：只发信号
            if msg.type in ("note_on", "note_off"):
                self.midi_message.emit(
                    msg.note, msg.velocity if msg.type == "note_on" else 0)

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

    def _on_midi(self, key: int, vel: int):
        if vel:
            self.piano.press(key, emit=False)
            self._note_on(key, vel)
        else:
            self.piano.release(key, emit=False)
            self._note_off(key)

    def closeEvent(self, event):
        if not self._confirm_discard():
            event.ignore()
            return
        self.settings.setValue("window_geometry", self.saveGeometry())
        self.settings.setValue("window_state", self.saveState())
        self.settings.sync()
        QApplication.instance().removeEventFilter(self)
        self._stop_demo()
        if self._midi_in:
            self._midi_in.close()
        self.engine.close()
        if self.sf:
            self.sf.close()
        self._edit_copy_dir.cleanup()
        super().closeEvent(event)
