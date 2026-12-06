# 更新日志

## 1.0
首个正式版本（原生 GTK3 界面，自带代理内核）。

### 界面
- **原生 GTK3**（`ui_gtk.py`），不依赖内嵌 WebKit
- 概览：上传/下载/内存/连接数卡片 + Cairo 双折线流量图 + 系统代理 / TUN 开关
- 代理：分组折叠、节点按钮、单组测速 / 全部测速（延迟三色分级、自动展开、组头显示最快延迟）、点选切换
- 订阅：配置列表（用量进度条 + 到期日期）、应用 / 重命名（行内中文输入）/ 用量 / 更新 / 删除、剪贴板粘贴导入
- 设置：代理端口、局域网代理、系统代理、开机自启、内核状态、重启 / 退出
- 快捷键 `Ctrl+1~4` 切页、`Ctrl+Q` 退出；托盘菜单与面板状态双向同步

### 后端
- 包内自带 mihomo 1.19.31（`/usr/local/libexec/harbor/mihomo`）与打过 FreeBSD TUN 补丁的 sing-box
- `harbor-core` rc 服务：FIB1 隔离防回环、首次自动生成默认配置、检测到系统 mihomo 时自动让路
- `clashctl`：配置名校验、删除当前配置自动重置、改端口同步重启 TUN、无 curl 时用 fetch 兜底
- 订阅下载错误可读化（401/403 显示服务商原因），TUN 下走 FIB1 直连重试
- 托盘：SNI 独立 DBus 连接，退出时注销图标并关闭连接（约 0.5 秒），避免残留图标

### 局域网代理
- 局域网代理改用**独立监听器**（`listeners`, 绑 0.0.0.0），本机 mixed-port 只监听 127.0.0.1，
  互不干扰
- 新增「局域网端口」自定义（默认 7892，可改任意 1025-65534），设置页直接显示
  「其他设备用 192.168.x.x : 端口」
- 实测：手机走 `192.168.31.121:7894` 访问 baidu/google 均 200

### 其它
- **移除网页端**（内嵌 WebKit 界面、本地 9099 网页面板、`harbor-web` 启动器）——
  只保留原生 GTK3 界面
- TUN 关闭时不再执行 `ifconfig tun9 destroy`：FreeBSD 上该调用在 sing-box 卡死时会阻塞在
  不可中断等待里（会堆出 D 状态进程，只能重启），现在只删路由 + 杀进程

### 安装
```sh
pkg install -y python312 py312-gobject3 xclip sudo
pkg add -f harbor-1.0.pkg
service harbor-fib start && service harbor-core start
```
