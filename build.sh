#!/bin/sh
# 在 FreeBSD 上构建 harbor 包（需要已用 ports 编译好带 TUN 的 sing-box）
set -eu
cd "$(dirname "$0")"
WORK=${WORKDIR:-$(mktemp -d)}
ROOT="$WORK/root"
rm -rf "$ROOT"
mkdir -p "$ROOT"
cp -R files/. "$ROOT/"

SB=${SINGBOX_BIN:-/usr/local/bin/sing-box}
if [ ! -x "$SB" ]; then
  echo "缺少 sing-box: $SB" >&2
  echo "请先按 README 用 ports 编译（需要 with_gvisor + with_clash_api）" >&2
  exit 1
fi
mkdir -p "$ROOT/usr/local/libexec/harbor"
cp "$SB" "$ROOT/usr/local/libexec/harbor/sing-box"

MH=${MIHOMO_BIN:-/usr/local/bin/mihomo}
if [ -x "$MH" ]; then
  cp "$MH" "$ROOT/usr/local/libexec/harbor/mihomo"
  chmod 755 "$ROOT/usr/local/libexec/harbor/mihomo"
  echo "bundled mihomo: $(basename "$MH")"
else
  echo "警告: 没找到 $MH，包内将不含代理内核（需要系统另装 mihomo）" >&2
fi
chmod 755 "$ROOT/usr/local/libexec/harbor/sing-box"

# 统一权限：可执行 755，数据 644，sudoers 440（否则普通用户启动面板会 Permission denied）
chmod 755 "$ROOT/usr/local/bin/"*
chmod 755 "$ROOT/usr/local/etc/rc.d/"*
find "$ROOT/usr/local/lib/harbor" -type d -exec chmod 755 {} +
find "$ROOT/usr/local/lib/harbor" -type f -exec chmod 644 {} +
chmod 644 "$ROOT/usr/local/etc/harbor/tun.json"
find "$ROOT/usr/local/share/icons" -type f -exec chmod 644 {} +
find "$ROOT/usr/local/share/applications" -type f -exec chmod 644 {} +
find "$ROOT/usr/local/share/licenses" -type d -exec chmod 755 {} +
find "$ROOT/usr/local/share/licenses" -type f -exec chmod 644 {} +
chmod 644 "$ROOT/usr/local/share/applications/harbor.desktop"
chmod 755 "$ROOT/etc/rc.conf.d"
chmod 644 "$ROOT/etc/rc.conf.d/"*
chmod 440 "$ROOT/usr/local/etc/sudoers.d/27-harbor"
chown -R root:wheel "$ROOT"
mkdir -p dist
# 生成 plist（相对 /usr/local 的路径清单）
(
  cd "$ROOT"
  find . -type f | sed 's|^\./||' | while read -r f; do
    case "$f" in
      usr/local/*) echo "${f#usr/local/}" ;;
      *)           echo "/$f" ;;
    esac
  done | sort
) > "$WORK/plist"
pkg create -m pkg -r "$ROOT" -p "$WORK/plist" -o dist
echo "---- 产物 ----"
ls -lh dist/
