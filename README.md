# DDShift 浏览器

DDShift 是一款本地多账号指纹浏览器（Windows x64），基于开源项目 Moltskin Browser（MIT 协议）修改而来。

## 安装

1. 运行 `DDShift-<版本>-Setup-x64.exe`，默认装在 `%LOCALAPPDATA%\DDShift`，不需要管理员权限。
2. 装完自动启动 DDShift，也可以双击桌面上的 DDShift 图标。

## 数据位置

- 数据目录：`%LOCALAPPDATA%\DDShift\data`（安装在 `%LOCALAPPDATA%\DDShift` 时由启动器写入 `data` 子目录）
- 本地接口：`http://127.0.0.1:8765`（同时兼容 BitBrowser `/api/v1/compat/bitbrowser/*` 接口）

## 内核

内置的 Chromium 内核（159.0.8154.113）来自 Moltskin Browser 项目，未作改动。
内核源码补丁见 `chromium/patches/`。

## 许可证

- DDShift 源码：MIT，见 `LICENSE`（原始版权归 Orlando Liu and Moltskin contributors）。
- 内核：BSD-3-Clause 及 Chromium 第三方许可，见 `NOTICE`。
- 名称与商标：见 `TRADEMARK.md`。
