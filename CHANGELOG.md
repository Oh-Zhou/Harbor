# 更新日志

## 1.1.0
- **包内自带代理内核**：mihomo v1.19.31 打进包里（`/usr/local/libexec/harbor/mihomo`），
  新增 `harbor-core` rc 服务；安装后不需要另外 `pkg install mihomo` 即可用代理
- 系统已有 mihomo 服务时自动让路，不抢端口、不冲突
- 内置内核走 FIB1（TUN 回环隔离），首次启动自动生成最小可用配置
- `clashctl restart/start/stop` 改为优先管理内置内核，兼容系统 mihomo
- 许可证文件随包安装（MIT + GPLv3 等），第三方说明补全 mihomo 源码位置

## 1.0.3
- TUN 开关状态每 5 秒与后端同步，窗口切回时也刷新（修复显示不同步）

## 1.0.2
- 包内附带许可证文件与第三方说明，`licenses: [MIT, GPLv3]`

## 1.0.1
- 修复图标权限（0600/0700 → 0644/0755），窗口与托盘使用 Harbor 图标
- 重建桌面快捷方式

## 1.0.0
- 首个版本：GTK3/WebKit2 面板、代理抽屉、测速、订阅、端口/局域网/系统代理、
  TUN（sing-box + FIB 隔离）、托盘、桌面图标
