<p align="center">
  <img src="assets/harbor.svg" width="120" alt="Harbor">
</p>

# Harbor

> 中文名：港湾

FreeBSD 上的 mihomo/clash 一体化图形代理面板，**包内自带 mihomo 内核与打过 FreeBSD TUN 补丁的 sing-box**。

GTK3 + WebKit2，**不额外占用本地端口**（界面通过 WebKit JS 消息桥直接和后台 Python 通信）。

## 功能

- 概览：实时上下行双折线面积图、内存、连接数、系统代理与 TUN 快捷开关
- 代理：按组折叠展示节点（记住展开状态），节点测速分级着色，点节点热切换
- 订阅：多配置管理（应用 / 重命名 / 流量用量进度条 / 更新 / 删除）、一键读取剪贴板导入
- 设置：混合端口（自动同步浏览器与 TUN）、**局域网代理开关 + 局域网端口自定义**、系统代理、开机自启
- **TUN 透明代理**：自带打过 FreeBSD TUN 补丁的 `sing-box 1.14.6`，脚本接管路由 + FIB1 防回环，失败自动回滚
- 托盘：SNI 图标（左键显隐切换，右键实时同步模式 / 系统代理 / TUN / 重启内核）

## 安装

> 自 1.1.0 起，安装包**自带前后端**：面板 + mihomo 内核 + sing-box TUN，
> 只需装好 GUI 运行时依赖并安装本包，导入订阅即可用代理（不需要另外 `pkg install mihomo`）。
> 如果系统里已经装了 mihomo 并启用 `mihomo` 服务，Harbor 会自动让路使用它。

```sh
pkg install -y python312 py312-gobject3 webkit2-gtk_41 xclip sudo
pkg add -f harbor-1.0.pkg

# 启动内置内核服务（若系统已有 service mihomo 在跑会自动让路）：
service harbor-fib start
service harbor-core start
```

`harbor-fib` 服务会：给内核开第二个路由表（FIB1）、给 mihomo 的 rc 脚本打补丁让它跑在 FIB1 里。
没做过这一步就开 TUN，代理自己会被 TUN 再抓一次形成回环 —— `clashctl tun-start` 会检测并自动补上。

> TUN 需要 `net.fibs=2`（写入 `/boot/loader.conf`）和 `net.add_addr_allfibs=1`（写入 `/etc/sysctl.conf`），装包时已自动配置，**重启一次**后完全生效（不重启也能用，脚本会运行时打开）。

## 为什么 TUN 要这么绕

FreeBSD 上：

1. mihomo 自带的 TUN 只支持 Linux/Windows/macOS，FreeBSD 直接报 `configure tun interface: invalid argument`；
2. sing-box 的 FreeBSD 补丁里 `auto_route` 有 bug，开启后 5 秒自关，所以由 `clashctl tun-start` 手工接管 `0.0.0.0/1` 和 `128.0.0.0/1` 路由；
3. 协议栈只能用 `system`（`gvisor` 会卡大包，TLS 握手后无数据）；
4. 最大的坑：默认路由被 TUN 接管后，**代理自己的出站流量也会被 TUN 抓走**，形成无限回环（实测能瞬间堆到几万连接）。解法是把 mihomo 放进独立的 FIB1 路由表，它的出站和 DNS 不经过 FIB0 的 TUN 路由。

## 自己编译 sing-box（可选）

```sh
# /etc/make.conf
net_sing-box_SET+=CLASH_API GVISOR QUIC UTLS
GO_GOSUMDB=off
GO_GOPROXY=https://goproxy.cn,direct

pkg install -y go127
cd /usr/ports/net/sing-box && make deinstall reinstall
sing-box version   # Tags: with_clash_api,with_gvisor,with_quic,with_utls
```

## 打包

```sh
./build.sh          # 产物在 dist/harbor-1.0.pkg
```

`build.sh` 会把 `/usr/local/bin/sing-box` 与 `/usr/local/bin/mihomo` 打进包里的 `/usr/local/libexec/harbor/`，面板优先管理内置版本，同时兼容系统已有的服务。

## 常用命令

```sh
clashctl restart      # 重启代理内核
clashctl tun-start    # 开 TUN（自动校验，失败回滚）
clashctl tun-state    # on / off
clashctl tun-stop
```

## 许可

- **Harbor 自身代码**（面板 / 脚本 / 图标 / 文档）：**MIT**，见 [LICENSE](LICENSE)
- **包内打包的 sing-box 二进制**：**GPL-3.0-or-later**（含名称附加条款）
- **包内打包的 mihomo 二进制**：**GPL-3.0**
  （对应源码与构建参数见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)）
- **btop**（若使用汉化补丁）：Apache-2.0

许可证全文放在 [`LICENSES/`](LICENSES/) 目录，随包安装在
`/usr/local/share/licenses/harbor/`。
