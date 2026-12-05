# 更新日志

## 1.1.2
- 订阅配置支持**重命名**（原地编辑，支持 Enter 确认 / Esc 取消，同名防冲突，自动同步 `.url` / `.info` / `.active`）
- 订阅页显示每个配置的**流量用量视图**（已用 / 总量 / 剩余 / 到期日期 + 进度条，支持一键刷新用量）
- 实时流量图重做：上传/下载**双折线 + 面积填充 + 网格 + 实时图例**，窗口隐藏到后台时自动暂停重绘省 CPU
- 订阅页新增「粘贴」按钮：一键从系统剪贴板填入链接并自动起名；恢复中文输入法支持并修复 WebView 点击焦点
- 修复多订阅下删除「当前生效配置」仍残留旧节点、开着 TUN 改端口断网、TUN 节点失效时无法更新订阅（新增 FIB1 直连兜底）等问题
- 修复托盘右键菜单勾选状态不刷新、点开关阻塞主线程，以及 GTK 兜底菜单 `NameError`；支持左键点击托盘显隐面板与托盘/面板双向状态同步
- 设置页新增「开机自启（后台驻留托盘）」开关；加固 `clashctl` 配置名安全校验、无 `curl` 环境的 `fetch` 回退与备份自动清理
- 订阅下载错误可读化：401/403 等 HTTP 错误会显示服务商返回的真实原因（如「IP 鉴权失败，请先登录」），并对 5xx 与 UA 做重试

### 1.1.2 渲染修复（重要）
- **修复窗口画面卡住/残留**：不再用 `WEBKIT_DISABLE_COMPOSITING_MODE=1`（该变量在
  FreeBSD+NVIDIA 上会让 WebView 停止重绘，表现为「输入框打字看不见」「叉掉窗口再开是旧画面」）
- 窗口 show/map 时强制多次重绘，兜底修复 hide→show 后的残留画面
- 托盘新增「刷新界面」项（整页重载），画面异常时可一键恢复
- 退出逻辑重做：托盘/设置页「退出」先让 DBus 方法正常返回（避免 NoReply 与幽灵图标），后台线程再注销 SNI 图标、关闭连接并强制退出，全程约 0.5 秒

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
