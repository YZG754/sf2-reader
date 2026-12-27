"""轻量多语言：字典翻译表，简体中文 / English / 日本語。

核心层（解析警告、导出表头、生成器名称）与 GUI 共用同一张表。
默认中文；GUI 启动时按保存的设置或系统语言调用 set_language()。
"""
from __future__ import annotations

LANGUAGES = {
    "zh": "简体中文",
    "en": "English",
    "ja": "日本語",
}

_current = "zh"


def set_language(code: str) -> str:
    global _current
    if code in LANGUAGES:
        _current = code
    return _current


def get_language() -> str:
    return _current


def detect_language(locale_name: str = "") -> str:
    """由系统 locale 名（如 zh_CN / en_US / ja_JP）推断界面语言，
    不支持的语言回退中文。"""
    name = (locale_name or "").lower().replace("-", "_")
    if name.startswith("ja"):
        return "ja"
    if name.startswith("en"):
        return "en"
    return "zh"  # zh 及其他语言都回退中文


def tr(key: str, **fmt) -> str:
    entry = STRINGS.get(key)
    if entry is None:
        return key
    text = entry.get(_current) or entry.get("zh") or key
    if fmt:
        try:
            text = text.format(**fmt)
        except (KeyError, IndexError):
            pass
    return text


def _s(zh, en, ja):
    return {"zh": zh, "en": en, "ja": ja}


STRINGS = {
    # ---- 应用 / 菜单 ----
    "app_name": _s("SF2 读取器", "SF2 Reader", "SF2 リーダー"),
    "menu_file": _s("文件", "File", "ファイル"),
    "menu_edit": _s("编辑", "Edit", "編集"),
    "menu_tools": _s("工具", "Tools", "ツール"),
    "menu_language": _s("语言 Language", "语言 Language", "语言 Language"),
    "menu_help": _s("帮助", "Help", "ヘルプ"),
    "act_open": _s("打开…", "Open…", "開く…"),
    "act_save_as": _s("另存为…", "Save As…", "名前を付けて保存…"),
    "act_save": _s("保存（覆盖前自动备份）", "Save (auto-backup first)",
                   "保存（上書き前に自動バックアップ）"),
    "act_export_list": _s("导出预设列表…", "Export Preset List…",
                          "プリセット一覧を書き出し…"),
    "act_batch_export": _s("批量导出文件夹…", "Batch Export Folder…",
                           "フォルダを一括書き出し…"),
    "act_quit": _s("退出", "Quit", "終了"),
    "act_undo": _s("撤销", "Undo", "元に戻す"),
    "act_redo": _s("重做", "Redo", "やり直し"),
    "act_associate": _s("关联 .sf2 文件（双击打开）",
                        "Associate .sf2 files (double-click to open)",
                        ".sf2 ファイルを関連付ける（ダブルクリックで開く）"),
    "act_midi_kb": _s("连接 MIDI 键盘", "Connect MIDI Keyboard",
                      "MIDI キーボードを接続"),
    "act_about": _s("关于", "About", "このアプリについて"),

    # ---- 主界面 ----
    "no_file": _s("未打开文件", "No file open", "ファイル未オープン"),
    "open_sf2": _s("打开 SF2", "Open SF2", "SF2 を開く"),
    "search_placeholder": _s("搜索预设名称…", "Search preset names…",
                             "プリセット名を検索…"),
    "sort_bank_patch": _s("按 Bank/Patch", "By Bank/Patch", "Bank/Patch 順"),
    "sort_name": _s("按名称", "By Name", "名前順"),
    "sort_key_range": _s("按键位范围", "By Key Range", "キー範囲順"),
    "col_name": _s("名称", "Name", "名前"),
    "col_keys": _s("键位", "Keys", "キー"),
    "btn_new": _s("新建", "New", "新規"),
    "btn_copy": _s("复制", "Copy", "複製"),
    "btn_rename_bank": _s("改名/Bank", "Rename/Bank", "名前/Bank"),
    "btn_delete": _s("删除", "Delete", "削除"),
    "tab_detail": _s("详情", "Details", "詳細"),
    "tab_samples": _s("采样", "Samples", "サンプル"),
    "tab_roll": _s("钢琴卷帘", "Piano Roll", "ピアノロール"),
    "velocity": _s("力度", "Velocity", "ベロシティ"),
    "piano_hint": _s("鼠标点键盘，或用电脑键盘 Z 行 / Q 行弹奏",
                     "Click the keys, or play with the Z / Q rows",
                     "鍵盤をクリック、または Z / Q 行キーで演奏"),
    "col_item": _s("项目", "Item", "項目"),
    "col_value": _s("值", "Value", "値"),
    "edit_zone_btn": _s("编辑选中乐器区域…", "Edit Selected Instrument Zone…",
                        "選択中の楽器ゾーンを編集…"),
    "play_sample": _s("播放采样", "Play Sample", "サンプル再生"),
    "edit_sample_btn": _s("编辑采样…", "Edit Sample…", "サンプルを編集…"),
    "roll_play": _s("▶ 循环播放", "▶ Loop Play", "▶ ループ再生"),
    "roll_stop": _s("■ 停止", "■ Stop", "■ 停止"),
    "import_midi": _s("导入 MIDI…", "Import MIDI…", "MIDI を読み込む…"),
    "clear": _s("清空", "Clear", "クリア"),
    "loop_beats": _s("循环(拍)", "Loop (beats)", "ループ(拍)"),
    "roll_hint": _s("点击画音符 · 拖动移动 · 拖右边缘改长短 · 滚轮改力度 · 右键删除",
                    "Click to draw · drag to move · drag right edge to resize · "
                    "wheel for velocity · right-click to delete",
                    "クリックで描画 · ドラッグで移動 · 右端で長さ変更 · "
                    "ホイールでベロシティ · 右クリックで削除"),
    "status_drop_hint": _s("把 .sf2 文件拖进来，或用「文件 → 打开」",
                           "Drop an .sf2 file here, or use File → Open",
                           ".sf2 ファイルをドロップ、または「ファイル → 開く」"),
    "file_info": _s("{mb:.1f} MB · 预设 {presets} · 乐器 {instruments} · 采样 {samples}",
                    "{mb:.1f} MB · {presets} presets · {instruments} instruments · {samples} samples",
                    "{mb:.1f} MB · プリセット {presets} · 楽器 {instruments} · サンプル {samples}"),

    # ---- 打开 / 状态 ----
    "dlg_open_sf2": _s("打开 SF2", "Open SF2", "SF2 を開く"),
    "filter_sf2_all": _s("SoundFont (*.sf2);;所有文件 (*)",
                         "SoundFont (*.sf2);;All files (*)",
                         "SoundFont (*.sf2);;すべてのファイル (*)"),
    "filter_sf2": _s("SoundFont (*.sf2)", "SoundFont (*.sf2)",
                     "SoundFont (*.sf2)"),
    "open_failed": _s("打开失败", "Open Failed", "開けませんでした"),
    "open_failed_msg": _s("无法打开文件：\n{error}", "Could not open file:\n{error}",
                          "ファイルを開けませんでした：\n{error}"),
    "opened_with_warnings": _s("已打开（有警告）：{warnings}",
                               "Opened (with warnings): {warnings}",
                               "開きました（警告あり）：{warnings}"),
    "opened": _s("已打开 {name}", "Opened {name}", "{name} を開きました"),
    "preset_status": _s("{name}（Bank {bank} / Patch {patch}，键位 {lo}–{hi}）",
                        "{name} (Bank {bank} / Patch {patch}, keys {lo}–{hi})",
                        "{name}（Bank {bank} / Patch {patch}、キー {lo}–{hi}）"),
    "select_preset_first": _s("先打开 SF2 并选中一个预设",
                              "Open an SF2 and select a preset first",
                              "まず SF2 を開いてプリセットを選んでください"),

    # ---- 详情树 / 采样页 ----
    "tree_preset": _s("预设 {name}", "Preset {name}", "プリセット {name}"),
    "tree_preset_zone": _s("预设区域 {n}", "Preset Zone {n}",
                           "プリセットゾーン {n}"),
    "tree_instrument": _s("乐器 {name}", "Instrument {name}", "楽器 {name}"),
    "tree_inst_zone": _s("乐器区域 {n}", "Instrument Zone {n}", "楽器ゾーン {n}"),
    "tree_file_info": _s("文件信息", "File Info", "ファイル情報"),
    "sample_row": _s("{i:4d}  {name}  ·  {length} 点 · {rate} Hz · 根音 {root}",
                     "{i:4d}  {name}  ·  {length} pts · {rate} Hz · root {root}",
                     "{i:4d}  {name}  ·  {length} 点 · {rate} Hz · ルート {root}"),
    "sample_title": _s("{name} · {length} 点 · {rate} Hz",
                       "{name} · {length} pts · {rate} Hz",
                       "{name} · {length} 点 · {rate} Hz"),
    "sample_read_failed": _s("采样读取失败：{error}",
                             "Failed to read sample: {error}",
                             "サンプルの読み込みに失敗：{error}"),
    "waveform_empty": _s("选择一个采样查看波形",
                         "Select a sample to view its waveform",
                         "サンプルを選ぶと波形を表示します"),
    "loop_start": _s("循环始", "Loop start", "ループ開始"),
    "loop_end": _s("循环终", "Loop end", "ループ終了"),

    # ---- 卷帘 / MIDI 导入 ----
    "dlg_import_midi": _s("导入 MIDI", "Import MIDI", "MIDI を読み込む"),
    "filter_midi": _s("MIDI 文件 (*.mid *.midi)", "MIDI files (*.mid *.midi)",
                      "MIDI ファイル (*.mid *.midi)"),
    "import_failed": _s("导入失败", "Import Failed", "読み込みに失敗"),
    "imported_notes": _s("已导入 {n} 个音符", "Imported {n} notes",
                         "{n} 個のノートを読み込みました"),

    # ---- 编辑 ----
    "undone": _s("已撤销", "Undone", "元に戻しました"),
    "redone": _s("已重做", "Redone", "やり直しました"),
    "ctx_edit_preset": _s("改名 / Bank / Patch…", "Rename / Bank / Patch…",
                          "名前 / Bank / Patch…"),
    "ctx_copy_preset": _s("复制预设", "Copy Preset", "プリセットを複製"),
    "ctx_delete_preset": _s("删除预设", "Delete Preset", "プリセットを削除"),
    "dlg_edit_preset": _s("编辑预设", "Edit Preset", "プリセットを編集"),
    "field_name": _s("名称", "Name", "名前"),
    "btn_ok": _s("确定", "OK", "OK"),
    "btn_cancel": _s("取消", "Cancel", "キャンセル"),
    "dup_title": _s("Bank/Patch 重复", "Duplicate Bank/Patch",
                    "Bank/Patch が重複しています"),
    "dup_msg": _s("Bank {bank} / Patch {patch} 已存在预设「{name}」，两者会冲突。",
                  "Bank {bank} / Patch {patch} already has preset “{name}”; "
                  "they will conflict.",
                  "Bank {bank} / Patch {patch} には既に「{name}」があり、競合します。"),
    "delete_preset_title": _s("删除预设", "Delete Preset", "プリセットを削除"),
    "delete_preset_msg": _s("确定删除预设「{name}」？",
                            "Delete preset “{name}”?",
                            "プリセット「{name}」を削除しますか？"),
    "new_preset_title": _s("新建预设", "New Preset", "新規プリセット"),
    "new_preset_name": _s("新预设", "New Preset", "新規プリセット"),
    "name_prompt": _s("名称：", "Name:", "名前："),
    "copy_suffix": _s(" 副本", " copy", " コピー"),
    "edit_zone_title": _s("编辑区域", "Edit Zone", "ゾーンを編集"),
    "edit_zone_pick": _s("先在详情树里选中一个「乐器区域」。",
                         "Select an instrument zone in the detail tree first.",
                         "まず詳細ツリーで楽器ゾーンを選んでください。"),
    "dlg_edit_zone": _s("编辑乐器区域", "Edit Instrument Zone", "楽器ゾーンを編集"),
    "zone_key_lo": _s("键位下限", "Key range low", "キー範囲 下限"),
    "zone_key_hi": _s("键位上限", "Key range high", "キー範囲 上限"),
    "zone_vel_lo": _s("力度下限", "Velocity low", "ベロシティ 下限"),
    "zone_vel_hi": _s("力度上限", "Velocity high", "ベロシティ 上限"),
    "zone_root": _s("根音覆盖（-1=用采样原始音高）",
                    "Root key override (-1 = sample pitch)",
                    "ルートキー上書き（-1=サンプルの音高）"),
    "zone_fine": _s("微调（音分）", "Fine tune (cents)", "微調整（セント）"),
    "zone_atten": _s("衰减（centibel，10 cB = 1 dB，0最响）",
                     "Attenuation (centibels, 0 = loudest)",
                     "減衰（センチベル、0 が最大音量）"),
    "zone_pan": _s("声像（-500左50%…0中央…500右50%）", "Pan (-500 = L 50% … 0 = C … 500 = R 50%)",
                   "パン（-500 左 … 500 右）"),
    "zone_attack": _s("包络起音（timecents，0 = 1 秒）", "Envelope attack (timecents, 0 = 1 s)",
                      "エンベロープ アタック（timecents）"),
    "zone_decay": _s("包络衰减（timecents）", "Envelope decay (timecents)",
                     "エンベロープ ディケイ（timecents）"),
    "zone_sustain": _s("包络延音衰减（centibel）",
                       "Envelope sustain drop (centibels)",
                       "エンベロープ サステイン減衰（センチベル）"),
    "zone_release": _s("包络释音（timecents）", "Envelope release (timecents)",
                       "エンベロープ リリース（timecents）"),
    "dlg_edit_sample": _s("编辑采样", "Edit Sample", "サンプルを編集"),
    "sample_loop_start": _s("循环起点", "Loop start", "ループ開始点"),
    "sample_loop_end": _s("循环终点", "Loop end", "ループ終了点"),
    "sample_pitch": _s("原始音高", "Original pitch", "元の音高"),
    "sample_pitch_corr": _s("音高修正（音分）", "Pitch correction (cents)",
                            "音高補正（セント）"),

    # ---- 保存 / 导出 ----
    "dlg_save_as": _s("另存为", "Save As", "名前を付けて保存"),
    "save_failed": _s("保存失败", "Save Failed", "保存に失敗"),
    "saved_as": _s("已另存为 {path}", "Saved as {path}",
                   "{path} に保存しました"),
    "overwrite_title": _s("覆盖原文件", "Overwrite Original", "元のファイルを上書き"),
    "overwrite_msg": _s("覆盖 {name}？\n首次覆盖前备份为 .bak（永不覆盖），之后每次留时间戳备份（保留最近 5 份）。",
                        "Overwrite {name}?\nThe first overwrite keeps a .bak forever; later saves leave timestamped backups (newest 5 kept).",
                        "{name} を上書きしますか？\n初回は .bak を保持し、以降はタイムスタンプ付きバックアップ（最新 5 件）を残します。"),
    "saved_backup": _s("已保存（备份：首次 .bak 永不覆盖，之后时间戳备份保留最近 5 份）",
                       "Saved (backup: first .bak kept forever, then "
                       "timestamped backups, newest 5 kept)",
                       "保存しました（バックアップ：最初の .bak は保持、"
                       "以降はタイムスタンプ付きを最新 5 件保持）"),
    "dlg_export_list": _s("导出预设列表", "Export Preset List",
                          "プリセット一覧を書き出し"),
    "export_failed": _s("导出失败", "Export Failed", "書き出しに失敗"),
    "exported_to": _s("已导出到 {path}", "Exported to {path}",
                      "{path} に書き出しました"),
    "dlg_pick_sf2_folder": _s("选择 SF2 文件夹（含子文件夹）",
                              "Choose SF2 folder (incl. subfolders)",
                              "SF2 フォルダを選択（サブフォルダ含む）"),
    "dlg_pick_output_folder": _s("选择导出目标文件夹",
                                 "Choose output folder",
                                 "書き出し先フォルダを選択"),
    "export_format_title": _s("导出格式", "Export Format", "書き出し形式"),
    "export_format_prompt": _s("格式：", "Format:", "形式："),
    "batch_done_title": _s("批量导出完成", "Batch Export Done",
                           "一括書き出し完了"),
    "batch_done_msg": _s("成功 {ok} 个，失败 {failed} 个。\n汇总表：{summary}",
                         "{ok} succeeded, {failed} failed.\nSummary: {summary}",
                         "成功 {ok} 件、失敗 {failed} 件。\n集計表：{summary}"),

    # ---- 工具 / 关于 / 退出 ----
    "assoc_title": _s("文件关联", "File Association", "ファイルの関連付け"),
    "assoc_windows_only": _s("文件关联仅支持 Windows。",
                             "File association is Windows-only.",
                             "ファイルの関連付けは Windows のみ対応です。"),
    "assoc_done": _s("已关联 .sf2，双击即可用 SF2 读取器打开。",
                     ".sf2 associated — double-click opens SF2 Reader.",
                     ".sf2 を関連付けました。ダブルクリックで開けます。"),
    "assoc_failed": _s("关联失败", "Association Failed", "関連付けに失敗"),
    "midi_kb_title": _s("MIDI 键盘", "MIDI Keyboard", "MIDI キーボード"),
    "midi_no_lib": _s("未安装 mido / python-rtmidi，外接 MIDI 键盘不可用。\n"
                      "可运行 pip install mido python-rtmidi 后重试。",
                      "mido / python-rtmidi not installed; MIDI keyboard unavailable.\n"
                      "Run pip install mido python-rtmidi and retry.",
                      "mido / python-rtmidi が未インストールのため MIDI キーボードは使えません。\n"
                      "pip install mido python-rtmidi 後に再試行してください。"),
    "midi_no_device": _s("没有检测到 MIDI 输入设备。",
                         "No MIDI input device found.",
                         "MIDI 入力デバイスが見つかりません。"),
    "midi_pick_title": _s("选择 MIDI 设备", "Select MIDI Device",
                          "MIDI デバイスを選択"),
    "midi_pick_prompt": _s("设备：", "Device:", "デバイス："),
    "midi_connected": _s("MIDI 键盘已连接：{name}",
                         "MIDI keyboard connected: {name}",
                         "MIDI キーボード接続済み：{name}"),
    "about_title": _s("关于 SF2 读取器", "About SF2 Reader",
                      "SF2 リーダーについて"),
    "fluid_on": _s("已检测到 FluidSynth，使用它发声",
                   "FluidSynth detected and in use",
                   "FluidSynth を検出、使用中"),
    "fluid_off": _s("未检测到 FluidSynth，使用内置纯 Python 合成发声",
                    "FluidSynth not found; using built-in pure-Python synth",
                    "FluidSynth 未検出。内蔵の純 Python シンセを使用"),
    "about_html": _s(
        "<h2>SF2 读取器 {version}</h2>"
        "<p>打开、查看、试音、导出与编辑 SoundFont (.sf2) 文件。"
        "不随软件附带任何音色库。</p>"
        "<p>1.1：Windows 原生标题栏随主题变色、新建空白音色库、"
        "大库打开/保存/批量导出后台进行、参数显示人类单位、"
        "备份保留原件与最近 5 份时间戳备份。</p>"
        "<p>发声引擎：{fluid}。</p>"
        "<h3>组件与许可证</h3><ul>"
        "<li><b>本软件</b> — MIT License</li>"
        "<li><b>Python</b> — PSF License</li>"
        "<li><b>PySide6 / Qt</b> — LGPL v3（动态链接，未修改 Qt 本身）</li>"
        "<li><b>FluidSynth</b>（Windows 安装包内附，LGPL v2.1+，"
        "以独立 DLL 形式分发，可自行替换）</li>"
        "<li><b>mido / python-rtmidi</b>（可选）— MIT</li></ul>"
        "<p>PySide6 与 FluidSynth 为 LGPL 组件：本软件以动态链接方式使用，"
        "不修改其源码；分发时保留其许可证文本，用户可自行替换这些库文件。</p>",
        "<h2>SF2 Reader {version}</h2>"
        "<p>Open, inspect, audition, export and edit SoundFont (.sf2) files. "
        "No soundfonts are bundled.</p>"
        "<p>1.1: native Windows title bar follows the theme, new blank "
        "SoundFonts, background open/save/batch export for large libraries, "
        "human units for parameters, backups keep the original plus the "
        "newest 5 timestamped copies.</p>"
        "<p>Audio engine: {fluid}.</p>"
        "<h3>Components &amp; licenses</h3><ul>"
        "<li><b>This app</b> — MIT License</li>"
        "<li><b>Python</b> — PSF License</li>"
        "<li><b>PySide6 / Qt</b> — LGPL v3 (dynamically linked, Qt unmodified)</li>"
        "<li><b>FluidSynth</b> (bundled with the Windows installer, LGPL v2.1+, "
        "shipped as separate DLLs you may replace)</li>"
        "<li><b>mido / python-rtmidi</b> (optional) — MIT</li></ul>"
        "<p>PySide6 and FluidSynth are LGPL components, used via dynamic "
        "linking without source changes; their license texts are kept with "
        "the distribution and the library files can be replaced.</p>",
        "<h2>SF2 リーダー {version}</h2>"
        "<p>SoundFont (.sf2) ファイルを開く・見る・試聴・書き出し・編集できます。"
        "音色ライブラリは同梱していません。</p>"
        "<p>1.1：Windows ネイティブタイトルバーがテーマに追従、"
        "空のサウンドフォント新規作成、大きなライブラリの"
        "開く/保存/一括書き出しをバックグラウンド実行、"
        "パラメーターの人間単位表示、バックアップは原本＋最新 5 件保持。</p>"
        "<p>音声エンジン：{fluid}。</p>"
        "<h3>コンポーネントとライセンス</h3><ul>"
        "<li><b>本アプリ</b> — MIT License</li>"
        "<li><b>Python</b> — PSF License</li>"
        "<li><b>PySide6 / Qt</b> — LGPL v3（動的リンク、Qt 本体は未変更）</li>"
        "<li><b>FluidSynth</b>（Windows インストーラーに同梱、LGPL v2.1+、"
        "独立 DLL として配布・差し替え可能）</li>"
        "<li><b>mido / python-rtmidi</b>（任意）— MIT</li></ul>"
        "<p>PySide6 と FluidSynth は LGPL コンポーネントで、ソースを変更せず"
        "動的リンクで使用しています。ライセンス文は配布物に含め、"
        "ライブラリファイルは差し替え可能です。</p>"),
    "btn_close": _s("关闭", "Close", "閉じる"),
    "unsaved_title": _s("未保存的修改", "Unsaved Changes", "未保存の変更"),
    "unsaved_msg": _s("有未保存的修改，确定退出？",
                      "You have unsaved changes. Quit anyway?",
                      "未保存の変更があります。終了しますか？"),

    # ---- 导出文件内容 ----
    "export_header": _s("# {name}  预设 {n} 个", "# {name}  {n} presets",
                        "# {name}  プリセット {n} 件"),
    "export_columns": _s("# bank\tpatch\t名称\t键位范围\t乐器",
                         "# bank\tpatch\tname\tkey range\tinstruments",
                         "# bank\tpatch\t名前\tキー範囲\t楽器"),
    "export_bad_format": _s("不支持的导出格式: {fmt}",
                            "Unsupported export format: {fmt}",
                            "対応していない書き出し形式: {fmt}"),
    "batch_ok": _s("成功", "OK", "成功"),
    "batch_failed": _s("失败", "Failed", "失敗"),
    "summary_filename": _s("汇总", "summary", "集計"),
    "summary_columns": _s("# 文件\t状态\t预设\t乐器\t采样\t输出文件\t警告/失败原因",
                          "# file\tstatus\tpresets\tinstruments\tsamples\toutput\twarnings/reason",
                          "# ファイル\t状態\tプリセット\t楽器\tサンプル\t出力\t警告/理由"),

    # ---- MIDI 解析错误 ----
    "midi_not_standard": _s("不是标准 MIDI 文件（缺少 MThd）",
                            "Not a standard MIDI file (missing MThd)",
                            "標準 MIDI ファイルではありません（MThd がありません）"),
    "midi_smpte": _s("不支持 SMPTE 时间码的 MIDI 文件",
                     "SMPTE timecode MIDI files are not supported",
                     "SMPTE タイムコードの MIDI には対応していません"),

    # ---- 解析警告 ----
    "warn_empty": _s("文件为空", "File is empty", "ファイルが空です"),
    "warn_not_riff": _s("不是 RIFF/sfbk 文件（文件头不符）",
                        "Not a RIFF/sfbk file (bad header)",
                        "RIFF/sfbk ファイルではありません（ヘッダー不一致）"),
    "warn_riff_truncated": _s("RIFF 声明长度 {size} 超出文件实际大小，文件可能被截断",
                              "RIFF declared length {size} exceeds file size; "
                              "file may be truncated",
                              "RIFF 宣言長 {size} がファイルサイズを超えています。"
                              "切り捨てられた可能性があります"),
    "warn_chunk_truncated": _s("块 {chunk} 声明长度 {size} 超出文件，截断读取",
                               "Chunk {chunk} declared length {size} exceeds "
                               "file; reading truncated",
                               "チャンク {chunk} の宣言長 {size} がファイルを超えるため"
                               "切り捨てて読み込みます"),
    "warn_unknown_list": _s("未知 LIST 类型 {kind}，跳过",
                            "Unknown LIST type {kind}, skipped",
                            "未知の LIST タイプ {kind} をスキップ"),
    "warn_list_short": _s("LIST 块过短，跳过", "LIST chunk too short, skipped",
                          "LIST チャンクが短すぎるためスキップ"),
    "warn_non_list": _s("顶层出现非 LIST 块 {chunk}，跳过",
                        "Non-LIST chunk {chunk} at top level, skipped",
                        "トップレベルに LIST でないチャンク {chunk}、スキップ"),
    "warn_no_sdta": _s("缺少 sdta/smpl 音频数据块",
                       "Missing sdta/smpl audio data chunk",
                       "sdta/smpl 音声データチャンクがありません"),
    "warn_no_pdta": _s("缺少 pdta 块，无法读出预设",
                       "Missing pdta chunk; presets cannot be read",
                       "pdta チャンクがなく、プリセットを読めません"),
    "warn_subchunk_overflow": _s("子块 {chunk} 超出父块范围，截断读取",
                                 "Subchunk {chunk} exceeds parent; reading truncated",
                                 "サブチャンク {chunk} が親を超えるため切り捨てて読み込みます"),
    "warn_unknown_sdta": _s("sdta 中未知子块 {chunk}，跳过",
                            "Unknown sdta subchunk {chunk}, skipped",
                            "sdta 内の未知サブチャンク {chunk} をスキップ"),
    "warn_unknown_pdta": _s("pdta 中未知子块 {chunk}，跳过",
                            "Unknown pdta subchunk {chunk}, skipped",
                            "pdta 内の未知サブチャンク {chunk} をスキップ"),
    "warn_rec_multiple": _s("{chunk} 大小 {size} 不是记录长度 {rec} 的整数倍，尾部忽略",
                            "{chunk} size {size} is not a multiple of record "
                            "length {rec}; tail ignored",
                            "{chunk} サイズ {size} はレコード長 {rec} の倍数ではありません。"
                            "末尾を無視します"),
    "warn_missing_subchunk": _s("pdta 缺少 {chunk} 子块",
                                "pdta is missing the {chunk} subchunk",
                                "pdta に {chunk} サブチャンクがありません"),
    "warn_record_failed": _s("{chunk} 第 {i} 条记录读取失败",
                             "Failed to read {chunk} record {i}",
                             "{chunk} レコード {i} の読み込みに失敗"),
    "warn_bag_index": _s("{label} 区域 {i} 的生成器索引异常 ({start}..{end})，已钳制",
                         "{label} zone {i} generator index out of range "
                         "({start}..{end}), clamped",
                         "{label} ゾーン {i} のジェネレーター索引が異常 "
                         "({start}..{end})、クランプしました"),
    "warn_no_eos": _s("shdr 缺少 EOS 结束标记", "shdr is missing the EOS marker",
                      "shdr に EOS 終端マーカーがありません"),
    "warn_no_eoi": _s("inst 缺少 EOI 结束标记", "inst is missing the EOI marker",
                      "inst に EOI 終端マーカーがありません"),
    "warn_no_eop": _s("phdr 缺少 EOP 结束标记", "phdr is missing the EOP marker",
                      "phdr に EOP 終端マーカーがありません"),
    "label_instrument": _s("乐器「{name}」", "Instrument “{name}”", "楽器「{name}」"),
    "label_preset": _s("预设「{name}」", "Preset “{name}”", "プリセット「{name}」"),
    "warn_bad_instrument_ref": _s("预设「{name}」引用了不存在的乐器 #{idx}",
                                  "Preset “{name}” references missing instrument #{idx}",
                                  "プリセット「{name}」が存在しない楽器 #{idx} を参照しています"),
    "warn_bad_sample_ref": _s("乐器「{name}」引用了不存在的采样 #{idx}",
                              "Instrument “{name}” references missing sample #{idx}",
                              "楽器「{name}」が存在しないサンプル #{idx} を参照しています"),
    "sample_index_error": _s("采样索引越界: {index}",
                             "Sample index out of range: {index}",
                             "サンプル索引が範囲外です: {index}"),
    "warn_sample_range": _s("采样「{name}」范围 {start}..{end} 超出 smpl 数据",
                            "Sample “{name}” range {start}..{end} exceeds smpl data",
                            "サンプル「{name}」範囲 {start}..{end} が smpl データを超えています"),

    # ---- INFO 块标签 ----
    "info_ifil": _s("SF2版本", "SF2 version", "SF2 バージョン"),
    "info_isng": _s("合成引擎", "Synth engine", "シンセエンジン"),
    "info_INAM": _s("名称", "Name", "名前"),
    "info_ICRD": _s("创建日期", "Creation date", "作成日"),
    "info_IENG": _s("作者", "Author", "作者"),
    "info_IPRD": _s("产品", "Product", "製品"),
    "info_ICOP": _s("版权", "Copyright", "著作権"),
    "info_ICMT": _s("注释", "Comment", "コメント"),
    "info_ISFT": _s("制作软件", "Software", "制作ソフト"),
    "info_IROM": _s("ROM名称", "ROM name", "ROM 名"),
    "info_iver": _s("ROM版本", "ROM version", "ROM バージョン"),

    # ---- 生成器名称 ----
    "gen_unknown": _s("参数{n}", "Generator {n}", "ジェネレーター{n}"),
    "gen_0": _s("采样起始偏移", "Sample start offset", "サンプル開始オフセット"),
    "gen_1": _s("采样结束偏移", "Sample end offset", "サンプル終了オフセット"),
    "gen_2": _s("循环起始偏移", "Loop start offset", "ループ開始オフセット"),
    "gen_3": _s("循环结束偏移", "Loop end offset", "ループ終了オフセット"),
    "gen_4": _s("采样起始粗偏移", "Sample start coarse offset",
                "サンプル開始粗オフセット"),
    "gen_5": _s("调制LFO→音高", "Mod LFO → pitch", "モジュレーションLFO→音高"),
    "gen_6": _s("颤音LFO→音高", "Vibrato LFO → pitch", "ビブラートLFO→音高"),
    "gen_7": _s("调制包络→音高", "Mod envelope → pitch", "モジュレーションEG→音高"),
    "gen_8": _s("滤波截止频率", "Filter cutoff", "フィルター カットオフ"),
    "gen_9": _s("滤波Q", "Filter Q", "フィルター Q"),
    "gen_10": _s("调制LFO→滤波", "Mod LFO → filter", "モジュレーションLFO→フィルター"),
    "gen_11": _s("调制包络→滤波", "Mod envelope → filter",
                 "モジュレーションEG→フィルター"),
    "gen_12": _s("采样结束粗偏移", "Sample end coarse offset",
                 "サンプル終了粗オフセット"),
    "gen_13": _s("调制LFO→音量", "Mod LFO → volume", "モジュレーションLFO→音量"),
    "gen_15": _s("合唱发送", "Chorus send", "コーラス センド"),
    "gen_16": _s("混响发送", "Reverb send", "リバーブ センド"),
    "gen_17": _s("声像", "Pan", "パン"),
    "gen_21": _s("调制LFO延迟", "Mod LFO delay", "モジュレーションLFO ディレイ"),
    "gen_22": _s("调制LFO频率", "Mod LFO frequency", "モジュレーションLFO 周波数"),
    "gen_23": _s("颤音LFO延迟", "Vibrato LFO delay", "ビブラートLFO ディレイ"),
    "gen_24": _s("颤音LFO频率", "Vibrato LFO frequency", "ビブラートLFO 周波数"),
    "gen_25": _s("调制包络延迟", "Mod envelope delay", "モジュレーションEG ディレイ"),
    "gen_26": _s("调制包络起音", "Mod envelope attack", "モジュレーションEG アタック"),
    "gen_27": _s("调制包络保持", "Mod envelope hold", "モジュレーションEG ホールド"),
    "gen_28": _s("调制包络衰减", "Mod envelope decay", "モジュレーションEG ディケイ"),
    "gen_29": _s("调制包络延音", "Mod envelope sustain", "モジュレーションEG サステイン"),
    "gen_30": _s("调制包络释音", "Mod envelope release", "モジュレーションEG リリース"),
    "gen_31": _s("键位→调制包络保持", "Key → mod envelope hold",
                 "キー→モジュレーションEG ホールド"),
    "gen_32": _s("键位→调制包络衰减", "Key → mod envelope decay",
                 "キー→モジュレーションEG ディケイ"),
    "gen_33": _s("音量包络延迟", "Volume envelope delay", "音量EG ディレイ"),
    "gen_34": _s("音量包络起音", "Volume envelope attack", "音量EG アタック"),
    "gen_35": _s("音量包络保持", "Volume envelope hold", "音量EG ホールド"),
    "gen_36": _s("音量包络衰减", "Volume envelope decay", "音量EG ディケイ"),
    "gen_37": _s("音量包络延音", "Volume envelope sustain", "音量EG サステイン"),
    "gen_38": _s("音量包络释音", "Volume envelope release", "音量EG リリース"),
    "gen_39": _s("键位→音量包络保持", "Key → volume envelope hold",
                 "キー→音量EG ホールド"),
    "gen_40": _s("键位→音量包络衰减", "Key → volume envelope decay",
                 "キー→音量EG ディケイ"),
    "gen_41": _s("乐器", "Instrument", "楽器"),
    "gen_43": _s("键位范围", "Key range", "キー範囲"),
    "gen_44": _s("力度范围", "Velocity range", "ベロシティ範囲"),
    "gen_45": _s("循环起始粗偏移", "Loop start coarse offset",
                 "ループ開始粗オフセット"),
    "gen_46": _s("固定键位", "Fixed key", "固定キー"),
    "gen_47": _s("固定力度", "Fixed velocity", "固定ベロシティ"),
    "gen_48": _s("初始衰减", "Initial attenuation", "初期減衰"),
    "gen_50": _s("循环结束粗偏移", "Loop end coarse offset",
                 "ループ終了粗オフセット"),
    "gen_51": _s("粗调(半音)", "Coarse tune (semitones)", "粗調整(半音)"),
    "gen_52": _s("微调(音分)", "Fine tune (cents)", "微調整(セント)"),
    "gen_53": _s("采样", "Sample", "サンプル"),
    "gen_54": _s("采样模式", "Sample modes", "サンプルモード"),
    "gen_56": _s("音阶调谐", "Scale tuning", "スケールチューニング"),
    "gen_57": _s("独占组", "Exclusive class", "排他クラス"),
    "gen_58": _s("根音覆盖", "Root key override", "ルートキー上書き"),
    # ---- 采样导出 / WAV 导入 ----
    "export_sample_wav": _s("导出 WAV", "Export WAV", "WAV 書き出し"),
    "export_samples_batch": _s("批量导出采样…", "Batch Export Samples…",
                               "サンプル一括書き出し…"),
    "dlg_export_sample": _s("导出采样为 WAV", "Export Sample as WAV",
                            "サンプルを WAV に書き出し"),
    "filter_wav": _s("WAV 文件 (*.wav)", "WAV files (*.wav)", "WAV ファイル (*.wav)"),
    "sample_exported": _s("采样已导出到 {path}", "Sample exported to {path}",
                          "サンプルを {path} に書き出しました"),
    "dlg_pick_sample_folder": _s("选择采样导出文件夹",
                                 "Choose sample export folder",
                                 "サンプル書き出し先フォルダを選択"),
    "samples_exported": _s("已导出 {n} 个采样到 {path}",
                           "Exported {n} samples to {path}",
                           "{n} 個のサンプルを {path} に書き出しました"),
    "act_import_wav": _s("导入 WAV 新建预设…", "Import WAV as New Preset…",
                         "WAV を読み込んで新規プリセット…"),
    "btn_import_wav": _s("导入 WAV", "Import WAV", "WAV 読込"),
    "dlg_import_wav": _s("导入 WAV", "Import WAV", "WAV を読み込む"),
    "import_wav_settings": _s("导入设置（每个文件生成一个预设）",
                              "Import settings (one preset per file)",
                              "読み込み設定（ファイルごとにプリセット作成）"),
    "import_key_lo": _s("键位下限", "Key range low", "キー範囲 下限"),
    "import_key_hi": _s("键位上限", "Key range high", "キー範囲 上限"),
    "import_root": _s("根音（WAV 无 smpl 信息时用）",
                      "Root key (when WAV has no smpl info)",
                      "ルートキー（WAV に smpl 情報がない場合）"),
    "import_loop": _s("使用 WAV 的循环点", "Use loop points from WAV",
                      "WAV のループポイントを使う"),
    "import_bank": _s("Bank", "Bank", "Bank"),
    "import_done": _s("已导入 {n} 个 WAV，新建预设 {names}",
                      "Imported {n} WAV file(s); new presets: {names}",
                      "WAV {n} 件を読み込み、プリセット {names} を作成"),
    "import_failed_wav": _s("WAV 导入失败", "WAV Import Failed",
                            "WAV の読み込みに失敗"),
    "wav_not_riff": _s("不是 WAV 文件（缺少 RIFF/WAVE 头）",
                       "Not a WAV file (missing RIFF/WAVE header)",
                       "WAV ファイルではありません（RIFF/WAVE ヘッダーがありません）"),
    "wav_no_data": _s("WAV 文件缺少 fmt/data 块",
                      "WAV file is missing fmt/data chunks",
                      "WAV ファイルに fmt/data チャンクがありません"),
    "wav_unsupported": _s("不支持的 WAV 格式: format={fmt} bits={bits}",
                          "Unsupported WAV format: format={fmt} bits={bits}",
                          "対応していない WAV 形式: format={fmt} bits={bits}"),

    # ---- A/B 对比 ----
    "ab_label": _s("对比试听", "A/B audition", "A/B 試聴"),
    "ab_original": _s("A 原始", "A Original", "A 元の音"),
    "ab_edited": _s("B 编辑后", "B Edited", "B 編集後"),
    "ab_status_original": _s("试听：原始参数（打开文件时的状态）",
                             "Auditioning original parameters (as loaded)",
                             "試聴中：元のパラメーター（読み込み時）"),
    "ab_status_edited": _s("试听：编辑后参数", "Auditioning edited parameters",
                           "試聴中：編集後のパラメーター"),

    # ---- 最近打开 / 收藏 ----
    "menu_recent": _s("最近打开", "Recent Files", "最近開いたファイル"),
    "recent_empty": _s("（无）", "(none)", "（なし）"),
    "recent_clear": _s("清除最近列表", "Clear Recent List", "履歴をクリア"),
    "recent_missing": _s("文件不存在：{path}", "File not found: {path}",
                         "ファイルが見つかりません：{path}"),
    "fav_only": _s("只看收藏", "Favorites only", "お気に入りのみ"),
    "fav_toggle": _s("收藏/取消收藏预设", "Toggle Favorite Preset",
                     "プリセットをお気に入りに追加/解除"),
    "btn_favorite": _s("☆ 收藏", "☆ Favorite", "☆ お気に入り"),
    "btn_favorite_on": _s("★ 已收藏", "★ Favorited", "★ お気に入り済み"),

    # ---- v1.0: 主题 / 分组 / 波形 ----
    "menu_view": _s("视图", "View", "表示"),
    "menu_theme": _s("主题", "Theme", "テーマ"),
    "theme_system": _s("跟随系统", "Follow System", "システムに従う"),
    "theme_light": _s("浅色", "Light", "ライト"),
    "theme_dark": _s("深色", "Dark", "ダーク"),
    "bank_melodic": _s("Bank {bank} · 旋律（{n}）", "Bank {bank} · Melodic ({n})",
                       "Bank {bank} · メロディ（{n}）"),
    "bank_drums": _s("Bank {bank} · 鼓组（{n}）", "Bank {bank} · Drums ({n})",
                     "Bank {bank} · ドラム（{n}）"),
    "bank_other": _s("Bank {bank}（{n}）", "Bank {bank} ({n})",
                     "Bank {bank}（{n}）"),
    "wave_zoom_in": _s("放大", "Zoom In", "拡大"),
    "wave_zoom_out": _s("缩小", "Zoom Out", "縮小"),
    "wave_zoom_fit": _s("全览", "Fit", "全体"),
    "wave_hint": _s("滚轮缩放 · 拖动平移", "Wheel to zoom · drag to pan",
                    "ホイールで拡大 · ドラッグで移動"),

    # ---- v1.0: 踏板 / 弯音 ----
    "sustain": _s("延音踏板", "Sustain", "サステイン"),
    "sustain_hint": _s("按住空格或点按钮", "Hold Space or click",
                       "スペース長押しまたはクリック"),
    "pitch_bend": _s("弯音", "Bend", "ベンド"),

    # ---- v1.0: 卷帘导出 MIDI ----
    "export_midi": _s("导出 MIDI…", "Export MIDI…", "MIDI を書き出し…"),
    "dlg_export_midi": _s("导出钢琴卷帘为 MIDI", "Export Piano Roll as MIDI",
                          "ピアノロールを MIDI に書き出し"),
    "midi_exported": _s("已导出 {n} 个音符到 {path}",
                        "Exported {n} notes to {path}",
                        "{n} 個のノートを {path} に書き出しました"),
    "roll_empty": _s("钢琴卷帘是空的，先画几个音符",
                     "The piano roll is empty — draw some notes first",
                     "ピアノロールが空です。まずノートを描いてください"),

    # ---- v1.0: 批量编辑 / 历史 ----
    "batch_edit_btn": _s("批量编辑选中区域…", "Batch Edit Selected Zones…",
                         "選択ゾーンを一括編集…"),
    "batch_edit_title": _s("批量编辑乐器区域", "Batch Edit Instrument Zones",
                           "楽器ゾーンの一括編集"),
    "batch_pick": _s("先在详情树里选中乐器区域（可按住 Ctrl/Shift 多选）。",
                     "Select instrument zones in the detail tree first "
                     "(Ctrl/Shift for multiple).",
                     "まず詳細ツリーで楽器ゾーンを選んでください"
                     "（Ctrl/Shift で複数選択）。"),
    "batch_count": _s("将修改 {n} 个区域，勾选要改的项：",
                      "Editing {n} zone(s); tick what to change:",
                      "{n} 個のゾーンを編集します。変更する項目にチェック："),
    "batch_mode_delta": _s("相对增减", "Relative ±", "相対 ±"),
    "batch_mode_abs": _s("设为", "Set to", "設定値"),
    "batch_attenuation": _s("衰减（centibel，10 cB = 1 dB）", "Attenuation (centibels, 10 cB = 1 dB)",
                            "減衰（センチベル）"),
    "batch_pan": _s("声像（-500左50%…500右50%）", "Pan (-500 = L 50% … 500 = R 50%)", "パン（-500=左50%…500=右50%）"),
    "batch_fine": _s("微调（音分）", "Fine tune (cents)", "微調整（セント）"),
    "batch_coarse": _s("粗调（半音）", "Coarse tune (semitones)",
                       "粗調整（半音）"),
    "batch_key_lo": _s("键位下限平移", "Key low shift", "キー下限シフト"),
    "batch_key_hi": _s("键位上限平移", "Key high shift", "キー上限シフト"),
    "batch_vel_lo": _s("力度下限平移", "Velocity low shift",
                       "ベロシティ下限シフト"),
    "batch_vel_hi": _s("力度上限平移", "Velocity high shift",
                       "ベロシティ上限シフト"),
    "batch_root": _s("根音覆盖（-1=清除）", "Root key override (-1 = clear)",
                     "ルートキー上書き（-1=クリア）"),
    "batch_none": _s("没有勾选任何要改的项", "Nothing ticked to change",
                     "変更項目が選択されていません"),
    "batch_done": _s("已批量修改 {n} 个区域（一步撤销）",
                     "Batch-edited {n} zone(s) (single undo step)",
                     "{n} 個のゾーンを一括編集しました（1 回の取り消し）"),
    "act_history": _s("撤销历史面板", "Undo History Panel", "履歴パネル"),
    "history_title": _s("撤销历史", "Undo History", "編集履歴"),
    "history_hint": _s("点击任意一步跳转到该状态",
                       "Click a step to jump to that state",
                       "ステップをクリックするとその状態へ移動"),
    "history_empty": _s("还没有编辑记录", "No edits yet", "まだ編集がありません"),
    "hist_initial": _s("打开文件时", "As opened", "ファイルを開いた時点"),
    "hist_edit": _s("编辑", "Edit", "編集"),
    "hist_rename_preset": _s("预设改名为「{name}」", "Rename preset to “{name}”",
                             "プリセット名を「{name}」に変更"),
    "hist_bank_patch": _s("改「{name}」的 Bank/Patch",
                          "Change Bank/Patch of “{name}”",
                          "「{name}」の Bank/Patch を変更"),
    "hist_copy_preset": _s("复制预设「{name}」", "Copy preset “{name}”",
                           "プリセット「{name}」を複製"),
    "hist_delete_preset": _s("删除预设「{name}」", "Delete preset “{name}”",
                             "プリセット「{name}」を削除"),
    "hist_new_preset": _s("新建预设「{name}」", "New preset “{name}”",
                          "新規プリセット「{name}」"),
    "hist_zone_key": _s("改区域键位范围", "Edit zone key range",
                        "ゾーンのキー範囲を編集"),
    "hist_zone_vel": _s("改区域力度范围", "Edit zone velocity range",
                        "ゾーンのベロシティ範囲を編集"),
    "hist_zone_root": _s("改区域根音", "Edit zone root key",
                         "ゾーンのルートキーを編集"),
    "hist_zone_fine": _s("改区域微调", "Edit zone fine tune",
                         "ゾーンの微調整を編集"),
    "hist_zone_volume": _s("改区域音量", "Edit zone volume",
                           "ゾーンの音量を編集"),
    "hist_zone_pan": _s("改区域声像", "Edit zone pan", "ゾーンのパンを編集"),
    "hist_zone_envelope": _s("改区域包络", "Edit zone envelope",
                             "ゾーンのエンベロープを編集"),
    "hist_zone_gen": _s("改区域参数", "Edit zone parameter",
                        "ゾーンのパラメーターを編集"),
    "hist_batch_zones": _s("批量编辑 {n} 个区域", "Batch edit {n} zone(s)",
                           "{n} 個のゾーンを一括編集"),
    "hist_import_wav": _s("导入 WAV 新建预设", "Import WAV as new preset",
                          "WAV を読み込んで新規プリセット"),
    "hist_rename_sample": _s("采样改名为「{name}」", "Rename sample to “{name}”",
                             "サンプル名を「{name}」に変更"),
    "hist_sample_loop": _s("改采样循环点", "Edit sample loop points",
                           "サンプルのループポイントを編集"),
    "hist_sample_pitch": _s("改采样原始音高", "Edit sample original pitch",
                            "サンプルの元の音高を編集"),
}

STRINGS.update({
    "mode_view": _s("查看", "View", "閲覧"),
    "mode_edit": _s("编辑", "Edit", "編集"),
    "play_demo": _s("▶ 试听一段", "▶ Play Demo", "▶ 試聴"),
    "stop_demo": _s("■ 停止试听", "■ Stop Demo", "■ 試聴を停止"),
    "viewer_meta": _s("Bank {bank} · Patch {patch} · 键位 {lo}–{hi}",
                      "Bank {bank} · Patch {patch} · keys {lo}–{hi}",
                      "Bank {bank} · Patch {patch} · キー {lo}–{hi}"),
    "viewer_instruments": _s("乐器：{names}", "Instruments: {names}", "楽器：{names}"),
    "viewer_pick": _s("在左侧选一个音色", "Pick a preset on the left",
                      "左の一覧から音色を選んでください"),
    "viewer_no_file": _s("拖入一个 .sf2 文件开始", "Drop an .sf2 file to start",
                         ".sf2 ファイルをドロップして開始"),
    "unsaved_badge": _s("● 未保存", "● Unsaved", "● 未保存"),
    "btn_save_as_dots": _s("另存为…", "Save As…", "別名で保存…"),
    "btn_discard": _s("放弃修改", "Discard", "破棄する"),
    "unsaved_keep": _s("有未保存的修改。要先另存吗？",
                       "You have unsaved changes. Save them first?",
                       "未保存の変更があります。先に保存しますか？"),
})

STRINGS.update({
    # ---- v1.1: 新建空白库 / 原生窗口 / 后台任务 ----
    "act_new_blank": _s("新建空白音色库", "New Blank SoundFont",
                        "新規の空サウンドフォント"),
    "untitled_library": _s("未命名音色库", "Untitled SoundFont",
                           "無題のサウンドフォント"),
    "blank_created": _s("已新建空白音色库，导入 WAV 后另存为 .sf2",
                        "Blank SoundFont created — import WAVs, then Save As .sf2",
                        "空のサウンドフォントを作成しました。WAV を読み込んで .sf2 に保存してください"),
    "mica_backdrop": _s("云母（Mica）窗口背景", "Mica window backdrop",
                        "マイカ（Mica）ウィンドウ背景"),
    "task_opening": _s("正在打开 {name}…", "Opening {name}…",
                       "{name} を開いています…"),
    "task_saving": _s("正在保存 {name}…", "Saving {name}…",
                      "{name} を保存しています…"),
    "task_exporting": _s("正在导出…", "Exporting…", "書き出しています…"),
    "task_cancelling": _s("正在取消…", "Cancelling…", "キャンセル中…"),
    "task_cancelled": _s("已取消", "Cancelled", "キャンセルしました"),
    "task_progress_files": _s("{done}/{total} · {name}",
                              "{done}/{total} · {name}",
                              "{done}/{total} · {name}"),
    # ---- v1.1: 人类单位 / 有效值 ----
    "zone_coarse": _s("粗调（半音）", "Coarse tune (semitones)",
                      "粗調整（半音）"),
    "zone_inherited": _s("继承", "inherited", "継承"),
    "zone_overridden": _s("已覆盖", "overridden", "上書き済み"),
    "zone_default": _s("默认", "default", "既定値"),
    "zone_effective_hint": _s(
        "显示的是有效值（全局区域继承已解析）；只改动的项会写入本区域。",
        "Values shown are effective (global-zone inheritance resolved); "
        "only fields you change are written to this zone.",
        "表示は有効値（グローバルゾーンの継承を解決済み）。"
        "変更した項目だけがこのゾーンに書き込まれます。"),
    "sample_mode_none": _s("无循环", "No loop", "ループなし"),
    "sample_mode_loop": _s("循环", "Loop", "ループ"),
    "sample_mode_unused": _s("未使用", "Unused", "未使用"),
    "sample_mode_loop_release": _s("循环，松键后播完尾段",
                                   "Loop until release, then tail",
                                   "リリースまでループ後、末尾を再生"),
    "hist_zone_coarse": _s("改区域粗调", "Edit zone coarse tune",
                           "ゾーンの粗調整を編集"),
})
