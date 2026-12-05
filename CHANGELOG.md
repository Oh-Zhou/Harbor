# 更新日志

## 1.1.2
- 订阅配置支持**重命名**（订阅页「重命名」，原地编辑，同步 .url 与当前生效标记）
- 实时流量图重做：上传/下载**双折线 + 面积填充 + 网格 + 图例**（右上角实时数值）
- 订阅页新增「粘贴」按钮：从系统剪贴板填入订阅链接并自动起名（输入法异常时的兜底）
- 修复删除当前生效配置后，内核仍保留旧节点的问题（自动恢复默认空配置并重启）
- 面板强制使用简单输入法、WebView 启动即获取键盘焦点（缓解输入框打不了字）
- 订阅页显示每个配置的**流量用量**（已用/总量/剩余/到期，进度条），
  数据取自订阅商的 `Subscription-Userinfo` 响应头；导入/更新时自动抓取，
  每条配置还有「用量」按钮可手动刷新

## 1.1.1
- 托盘右键菜单修复：DBusMenu 的菜单项 type 只能是 standard/separator，
  之前把 check/radio 写进 type 导致模式/系统代理/TUN 条目被面板丢弃
- 补全 DBusMenu 的 `GetGroupProperties` / `GetProperty` 实现
- 增加 `ContextMenu` 兜底（GTK 菜单）
- 修复 WebKit 窗口透明/空白：启动脚本加 `WEBKIT_DISABLE_DMABUF_RENDERER=1`
  （NVIDIA 显卡上 WebKit 的 DMA-BUF 渲染器不可用）
- WebKit 渲染进程崩溃后自动重载页面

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
