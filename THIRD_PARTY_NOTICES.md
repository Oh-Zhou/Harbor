# 第三方组件与许可证

Harbor 自身代码（面板、脚本、图标、文档）使用 **MIT** 许可证，见 [LICENSE](LICENSE)。

但发布物里包含/依赖以下第三方组件，它们各自的许可证**必须**一并遵守。

## 1. sing-box（`dist/*.pkg` 里打包的二进制）

- 上游：https://github.com/SagerNet/sing-box
- 版本：**v1.14.6**（FreeBSD ports 的 `net/sing-box` 补丁版）
- 许可证：**GPL-3.0-or-later**，另加一条 GPLv3 §7 附加条款：
  「no derivative work may use the name or imply association with this
  application without prior consent」（未经许可，衍生作品不得使用其名称或暗示关联）
  全文见 [LICENSES/sing-box-LICENSE.txt](LICENSES/sing-box-LICENSE.txt) 和
  [LICENSES/GPL-3.0.txt](LICENSES/GPL-3.0.txt)。
- 包内位置：`/usr/local/libexec/harbor/sing-box`（仅 TUN 模式使用）
- **对应源码**（GPLv3 要求，同等可获取）：
  - 上游源码：`https://github.com/SagerNet/sing-box/tree/v1.14.6`
  - FreeBSD 补丁：`https://github.com/freebsd/freebsd-ports/tree/main/net/sing-box`
  - 构建参数：`net_sing-box_SET+=CLASH_API GVISOR QUIC UTLS`，
    `GO_GOSUMDB=off`、`GO_GOPROXY=https://goproxy.cn,direct`
  - 无法自行获取时，可在本仓库开 Issue 索取打好的源码 tarball（含补丁与
    `make.conf`），有效期自发布起 3 年。
- 我们只是把这个二进制当作**独立可执行文件**调用，未修改其源码逻辑、未与
  Harbor 代码静态链接，属于聚合分发；Harbor 的 MIT 不适用于该二进制。

## 2. mihomo / Clash.Meta（自 1.1.0 起随包分发）

- 上游：https://github.com/MetaCubeX/mihomo
- 版本：**v1.19.31**（FreeBSD ports 的 `net/mihomo` 二进制）
- 许可证：**GPL-3.0**，见 [LICENSES/mihomo-LICENSE.txt](LICENSES/mihomo-LICENSE.txt)
- 包内位置：`/usr/local/libexec/harbor/mihomo`
  （由 `harbor-core` rc 服务启动；若系统已装 mihomo 合并由 `service mihomo`
   管理，`harbor-core` 会自动让路，不冲突）
- **对应源码**：`https://github.com/MetaCubeX/mihomo/tree/v1.19.31`
  （FreeBSD 构建参数见 `https://github.com/freebsd/freebsd-ports/tree/main/net/mihomo`）
  无法自行获取时，可在本仓库开 Issue 索取打好的源码 tarball，有效期自发布起 3 年。
- 未修改其源码，仅作为独立可执行文件调用（改名/端口配置由 Harbor 的配置文件完成）。

## 3. btop 汉化补丁（可选，未包含在本仓库的发布物中）

- 上游：https://github.com/aristocratos/btop
- 许可证：**Apache-2.0**，见 [LICENSES/Apache-2.0.txt](LICENSES/Apache-2.0.txt)
- 如果以后把 `btop-zh` 的补丁/二进制放进仓库，必须：
  - 保留 Apache-2.0 许可证与 NOTICE；
  - 在改动文件里注明「modified by Harbor」；
  - 提供我们做的补丁源码（本机为 `/root/workspace/btop_desc_tr.py` 等）。

## 4. 系统库（动态链接，不随包分发）

- GTK3、WebKit2GTK、PyGObject：LGPL（GTK 为 LGPL-2.1+，WebKit 为 BSD-2-Clause/LGPL）
- 由用户系统提供，Harbor 仅运行时依赖，不打包这些库。

## 5. 图标与界面素材

- `harbor.svg`（灯塔）由本项目绘制，MIT。
- 桌面/菜单里引用的 `org.xfce.taskmanager` 等图标名来自系统图标主题，不随本仓库分发。
