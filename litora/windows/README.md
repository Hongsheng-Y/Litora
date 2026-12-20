# 从源代码构建 Litora

使用 Windows x64、CPython 3.12 x64、.NET Framework 4.8 和 WiX 3.14.1。在项目根目录运行命令。为每次全量构建准备独立工作目录，避免收录过期文件。

1. 从 [WiX 3.14.1 发布页](https://github.com/wixtoolset/wix3/releases/tag/wix3141rtm) 下载 wix314-binaries.zip，解压到 `build\work\wix`。该目录应直接包含 candle.exe、light.exe 和 WixUIExtension.dll。
2. 运行 `python litora/windows/prepare.py build/work`。脚本下载并校验嵌入式 Python 和 WebView2 SDK，在构建目录中安装指定版本的轮子。不会访问个人数据目录。
3. 运行 `python litora/windows/build.py build/work deps msi`。程序目录为 `build\work\package`，安装包在 `build\outputs`。仅更改应用源码时，同一工作区可运行 `python litora/windows/build.py build/work msi`。有删除或重命名文件时请重新全量构建。
4. 先以 `Litora.exe --workspace "绝对路径"` 指向一个单独的空目录进行启动和功能检查，再测试 MSI 安装、启动、升级、卸载和原工作区保留。

WebView2 使用系统版本。前端的字体、SVG 与 Markdown 资源位于项目的 litora/ui 目录。应用程序中不分发用户的 .env、PDF、书单或 SQLite 文件。请勿将运行过的用户工作区作为打包目录。