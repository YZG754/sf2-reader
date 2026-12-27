# SF2 读取器

打开、查看、试音、导出与编辑 SoundFont（`.sf2`）文件的桌面小工具。
面向普通音乐制作者：装好就能双击 `.sf2` 打开，不需要 Python 或任何开发环境。
Windows 10/11，中文界面，简洁但精致。能打开几百 MB 的音色库。

![界面截图](docs/screenshot.png)

## 功能

- **打开与查看**
  - 安装时可勾选关联 `.sf2`，双击即打开；也支持拖入窗口。
  - 左侧预设列表（Bank / Patch / 名称 / 键位范围），可搜索、可按 Bank·Patch / 名称 / 键位排序。
  - 选中预设后在详情页看它的乐器、区域、采样和全部参数。
  - 键位范围按乐器区域 43 号参数实算（没写按 0–127），鼓组、吉他奏法键一目了然。
- **试音**
  - 钢琴键盘：鼠标和电脑键盘（Z 行 / Q 行）都能弹，可调力度，
    当前预设有声音的键位高亮、无声键位变灰。
  - 钢琴卷帘：点击画音符、拖动移动、拖右边缘改长短、滚轮改力度、右键删除，
    循环播放，可导入 MIDI 试听。
  - 单个采样直接播放，显示波形和循环点。
  - 发声优先用系统 FluidSynth；没装则自动用内置纯 Python 合成
    （变调重采样 + 音量包络 + 循环 + 声像），照样能听。
  - 外接 MIDI 键盘：装了 `mido` / `python-rtmidi` 时可用（工具菜单里连接）。
- **导出**
  - 预设列表导出 TXT / CSV / JSON（Bank、Patch、名称、键位范围、乐器）。
  - 批量导出：选一个文件夹（含子文件夹），每个 SF2 各出一份，另出一份汇总表；
    读不出的文件在汇总里写明原因，不中断整批。
- **编辑**
  - 预设：改名、改 Bank/Patch（重复时提示）、复制、删除、新建。
  - 乐器区域：键位/力度范围、根音、微调、音量（衰减）、声像、音量包络。
  - 采样：改名、循环点、原始音高与音高修正。
  - 撤销/重做；默认「另存为」，覆盖原文件前自动备份 `.bak`。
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
可选发声引擎：系统安装 [FluidSynth](https://www.fluidsynth.org/) 后自动启用。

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
截断/垃圾文件、批量导出含坏文件。

## 项目结构

```
main.py                 入口
sf2reader/
  parser.py             RIFF/pdta 解析（纯 Python，mmap 按需读采样）
  model.py              预设/乐器/区域/采样模型与生成器常量
  writer.py             SF2 回写（重建 pdta，sdta 流式拷贝）
  export.py             TXT/CSV/JSON 导出与批量导出
  edit.py               编辑操作与撤销/重做
  synth.py              FluidSynth 调用 + 纯 Python 回退合成
  midi.py               最小 MIDI 文件解析（卷帘导入）
  gui/                  PySide6 界面
packaging/              PyInstaller spec、Inno Setup 脚本、构建批处理
tests/                  核心测试
```

## 许可证

本软件代码以 **MIT License** 发布，见 [LICENSE](LICENSE)。

第三方组件（不属于 MIT 范围，分发时请保留其许可证文本）：

| 组件 | 许可证 | 说明 |
| --- | --- | --- |
| Python | PSF License | 运行时 |
| PySide6 / Qt | LGPL v3 | 动态链接、未修改 Qt 本身；打包为 onedir，Qt 库以独立文件分发，用户可自行替换 |
| FluidSynth（可选） | LGPL v2.1+ | 系统自备时动态调用，不随包分发 |
| mido / python-rtmidi（可选） | MIT | MIDI 键盘输入 |

LGPL 说明：本软件以动态链接方式使用 PySide6/Qt 与 FluidSynth，不修改其源码；
应用自身代码保持 MIT 不受影响。分发安装包时，Qt 库文件与许可证文本随包提供，
满足 LGPL 的替换与告知要求。
