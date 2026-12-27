# SF2 读取器

打开、查看、试音、导出与编辑 SoundFont（`.sf2`）文件的桌面小工具。
面向普通音乐制作者：装好就能双击 `.sf2` 打开，不需要 Python 或任何开发环境。
Windows 10/11，简洁但精致。界面支持简体中文 / English / 日本語，
菜单「语言 Language」即时切换并记住选择；首次启动跟随系统语言。
浅色 / 深色主题（视图菜单，可跟随系统），暖白与暖灰两套同一气质。
能打开几百 MB 的音色库。当前版本 1.1.0。

![界面截图（浅色）](docs/screenshot.png)

![界面截图（深色）](docs/screenshot-dark.png)

![图标](docs/icon.png)

## 功能

- **Windows 原生窗口**（1.1）
  - 用系统原生边框与标题栏（不做自绘标题栏）：标题栏、边框颜色随
    浅色/深色主题同步（Win11 按调色板着色，Win10 深色标题栏），
    切换主题即时生效；视图菜单可开关云母（Mica）背景（默认关）。
  - 窗口位置/大小/最大化状态、主题与语言都会记住；任务栏与 Alt+Tab
    显示应用图标与标题，右键任务栏图标有最近打开的跳转列表。
  - Per-Monitor V2 DPI 感知：多屏不同缩放下不糊、跨屏自动重排。
- **查看器与编辑器分开**
  - 打开 `.sf2` 先进只读的**查看器**：选音色、弹键盘、点「试听一段」。
  - 右上角切到**编辑**后才出现改名/删除/导入/区域与采样编辑、撤销和另存为。
- **新建空白音色库**（1.1）：文件 → 新建空白音色库（Ctrl+N），
  内存里建一个空库直接进编辑器，导入 WAV 建预设后另存为 `.sf2`。
- **打开与查看**
  - 安装时可勾选关联 `.sf2`，双击即打开；也支持拖入窗口。
  - 左侧预设列表按 Bank 分组折叠（Bank 0 旋律 / Bank 128 鼓组），
    可搜索（跨组）、可按 Bank·Patch / 名称 / 键位排序、可只看收藏。
  - 选中预设后在详情页看它的乐器、区域、采样和全部参数；参数以
    人类单位显示（包络 `10.0 ms (-7973 tc)`、衰减 `3.0 dB (30 cB)`、
    声像 `L 25%`、滤波截止 kHz、粗调半音/微调音分），乐器与采样
    引用显示名称。编辑区域时显示解析过全局区域继承的**有效值**，
    逐项标明「已覆盖 / 继承 / 默认」，只改动的项才写入本区域。
  - 键位范围按乐器区域 43 号参数实算（没写按 0–127），鼓组、吉他奏法键一目了然。
- **试音**
  - 钢琴键盘：鼠标和电脑键盘（Z 行 / Q 行）都能弹，可调力度，
    当前预设有声音的键位高亮、无声键位变灰。
  - 延音踏板（按钮或按住空格）与弯音轮（±2 半音，松手回中），
    FluidSynth 与内置合成两条路径都生效。
  - 钢琴卷帘：点击画音符、拖动移动、拖右边缘改长短、滚轮改力度、右键删除，
    循环播放，可导入 MIDI 试听，也可把卷帘导出为 MIDI 文件。
  - 单个采样直接播放，波形可滚轮缩放、拖动平移，播放头实时移动，
    循环区有底纹标记。
  - Windows 安装包内附 FluidSynth 官方二进制（v2.3.6，LGPL，独立 DLL
    可替换），开箱即是低延迟发声；找不到时自动用内置纯 Python 合成
    （变调重采样 + 音量包络 + 循环 + 声像 + 低通滤波
    initialFilterFc/Q + 颤音/调制 LFO→音高，按住最长延音 12 秒，
    带音符缓存、32 复音抢占、后台渲染不卡界面），照样能听。
  - A/B 对比试听：底部切换「A 原始 / B 编辑后」，改参数前后直接对比。
  - 最近打开列表（文件菜单）与收藏预设（★，可只看收藏），都持久保存。
  - 外接 MIDI 键盘：装了 `mido` / `python-rtmidi` 时可用（工具菜单里连接）。
- **导出**
  - 预设列表导出 TXT / CSV / JSON（Bank、Patch、名称、键位范围、乐器）。
  - 批量导出：选一个文件夹（含子文件夹），每个 SF2 各出一份，另出一份汇总表；
    读不出的文件在汇总里写明原因，不中断整批。
  - 打开/保存/批量导出都在后台线程进行，带确定性进度条（按字节或
    文件数），可取消（取消保存不会动原文件），大库也不卡界面。
- **采样导出与 WAV 导入**
  - 单个采样导出 WAV，或批量导出选中/全部采样到文件夹；文件名带根音
    （如 `003_Piano_C4.wav`），循环点与原始音高写入 WAV 的 smpl 块。
  - 导入 WAV 新建采样/乐器/预设：支持 PCM 8/16/24/32 位与 float，
    双声道自动拆左右采样；可设 Bank、键位范围、根音与是否用循环点，
    保存后可被重新打开，采样数据逐字节一致。
- **编辑**
  - 预设：改名、改 Bank/Patch（重复时提示）、复制、删除、新建。
  - 乐器区域：键位/力度范围、根音、微调、音量（衰减）、声像、音量包络。
  - 采样：改名、循环点、原始音高与音高修正。
  - 批量编辑区域：详情树里多选乐器区域，一次改衰减/声像/微调/粗调
    （相对增减或设为）、键位/力度范围平移、根音覆盖，一步撤销。
  - 撤销/重做 + 撤销历史面板（编辑菜单）：每步有说明，
    点击任意一步跳转到该状态。
  - 默认「另存为」；覆盖保存自动备份：第一次的原件存为 `.bak`
    且永不覆盖，之后每次留 `.bak-YYYYMMDD-HHMMSS` 时间戳备份，
    只保留最近 5 份。
- **健壮性**：按 RIFF 块结构逐层解析（sfbk → INFO / sdta / pdta，按块头长度跳转），
  采样数据按需读取不整块载入内存；文件结构异常时读出能读的部分并给出警告，不崩溃。
- 不随软件附带任何音色库。

## 下载安装

到 [Releases](../../releases) 下载 `SF2Reader-Setup.exe` 运行即可。
安装时可自选安装位置，并可勾选是否设为 `.sf2` 默认打开器。

## 从源码运行

需要 Python 3.11+：

```bash
pip install -r requirements.txt
python main.py            # 或 python main.py 某个文件.sf2
```

可选依赖（MIDI 键盘）：`pip install mido python-rtmidi`。
源码运行时若系统装有 [FluidSynth](https://www.fluidsynth.org/) 会自动启用；
或把官方 win10-x64 包的 DLL 放到程序旁/`fluidsynth/` 子目录。

## 在 Windows 上打包

```bat
packaging\build_windows.bat
```

脚本会装依赖、用 PyInstaller 打出 `dist\SF2Reader\SF2Reader.exe`，
并在装有 Inno Setup 6 时生成安装包 `packaging\Output\SF2Reader-Setup.exe`。
仓库也带 GitHub Actions 工作流（`.github/workflows/build-windows.yml`）：
推送到 `main` 或打 `v*` 标签时在 `windows-latest` 上自动构建安装包，
标签构建会把安装包挂到 GitHub Release。

## 测试

```bash
python tests/test_sf2.py [某个.sf2 ...]
```

覆盖解析计数、键位范围、三格式导出、编辑往返（保存后重读校验）、
截断/垃圾文件、批量导出含坏文件、WAV 导入/采样导出、
MIDI 导出往返、批量编辑一步撤销与历史跳转、人类单位换算与有效值
继承、新建空白库往返、备份轮换（原件保留/最近 5 份/取消不动原文件）、
回退合成滤波与颤音、进度与取消。

## 项目结构

```
main.py                 入口
sf2reader/
  parser.py             RIFF/pdta 解析（纯 Python，mmap 按需读采样）
  model.py              预设/乐器/区域/采样模型与生成器常量
  writer.py             SF2 回写（重建 pdta，sdta 流式拷贝）
  export.py             TXT/CSV/JSON 导出与批量导出
  edit.py               编辑操作与撤销/重做
  synth.py              FluidSynth 调用（随包 DLL 优先）+ 纯 Python 回退合成（缓存/复音/滤波/颤音）
  wav_io.py             WAV 导入解析 / 采样导出（smpl 循环块）
  units.py              参数人类单位换算 + 全局区域继承有效值解析
  i18n.py               多语言翻译表（简体中文 / English / 日本語）
  midi.py               最小 MIDI 文件解析/写入（卷帘导入/导出）
  gui/                  PySide6 界面（theme.py 浅/深主题、widgets.py 键盘/波形/卷帘、
                        audio.py 试音引擎、controls.py 自绘控件、
                        win_native.py Windows 原生标题栏/DWM、workers.py 后台任务）
packaging/              PyInstaller spec、Inno Setup 脚本、构建批处理、app.manifest（DPI）
tests/                  核心测试
```

## 许可证

本软件代码以 **MIT License** 发布，见 [LICENSE](LICENSE)。

第三方组件（不属于 MIT 范围，分发时请保留其许可证文本）：

| 组件 | 许可证 | 说明 |
| --- | --- | --- |
| Python | PSF License | 运行时 |
| PySide6 / Qt | LGPL v3 | 动态链接、未修改 Qt 本身；打包为 onedir，Qt 库以独立文件分发，用户可自行替换 |
| FluidSynth 2.3.6 | LGPL v2.1+ | Windows 安装包内附官方二进制 DLL，动态调用、未修改，许可证文本随包（LICENSE-fluidsynth.txt），用户可自行替换 DLL |
| mido / python-rtmidi（可选） | MIT | MIDI 键盘输入 |

LGPL 说明：本软件以动态链接方式使用 PySide6/Qt 与 FluidSynth，不修改其源码；
应用自身代码保持 MIT 不受影响。分发安装包时，Qt 库文件与许可证文本随包提供，
满足 LGPL 的替换与告知要求。
