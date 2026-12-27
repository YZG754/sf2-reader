@echo off
chcp 65001 >nul
rem 在 Windows 10/11 上构建：需要 Python 3.11+ 和 Inno Setup 6
setlocal
cd /d %~dp0\..

python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :fail

python -m PyInstaller packaging\sf2reader.spec --noconfirm
if errorlevel 1 goto :fail

where iscc >nul 2>nul
if errorlevel 1 (
  echo 未找到 Inno Setup 的 iscc，跳过安装包生成。
  echo 可执行文件在 dist\SF2Reader\SF2Reader.exe
  goto :done
)
iscc packaging\installer.iss
if errorlevel 1 goto :fail
echo 安装包已生成：packaging\Output\SF2Reader-Setup.exe

:done
echo 构建完成。
exit /b 0

:fail
echo 构建失败，请看上面的报错。
exit /b 1
