#!/usr/bin/env python3
"""Harbor 后端（FreeBSD）：面板/托盘动作层 + 订阅管理 + 内核控制。

界面在 ui_gtk.py（原生 GTK3）。这里提供 action(cmd, data) 给界面调用，
所有特权操作通过加密的 sudo 白名单（clashctl）执行。
"""
import json, os, re, shlex, subprocess, sys, threading, time
from urllib import request as urlrequest
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
API = "http://127.0.0.1:9090"
CFG_CANDIDATES = ("/usr/local/etc/mihomo/config.yaml", "/usr/local/etc/sing-box/config.json")
TUN_DIR = "/usr/local/etc/harbor"
TUN_CFG = TUN_DIR + "/tun.json"
TUN_IF = "tun9"

# 注意：这台 FreeBSD 的 sing-box 补丁里 auto_route 有 bug（开启后 5 秒自关），
# 路由由 clashctl tun-start 手工接管；stack 必须用 system（gvisor 会卡大包）。
TUN_TEMPLATE = """{
  "log": {"level": "info", "timestamp": true},
  "inbounds": [
    {"type": "tun", "tag": "tun-in", "interface_name": "%s",
     "address": ["172.19.0.1/30"], "mtu": 1500,
     "auto_route": false, "strict_route": false, "stack": "system"}
  ],
  "outbounds": [
    {"type": "socks", "tag": "proxy", "server": "127.0.0.1", "server_port": 7890, "version": "5"},
    {"type": "direct", "tag": "direct"}
  ],
  "route": {"final": "proxy", "auto_detect_interface": false}
}""" % TUN_IF


QUIT = {"fn": None, "tray": None}


def request_quit(source="unknown"):
    """退出应用。

    注意：调用可能发生在 DBus 方法处理函数里（托盘菜单点击），这时不能立刻关闭
    SNI 的 DBus 连接，否则调用方会收到 NoReply、面板可能残留图标。所以先让方法
    正常返回并发出回复，再由后台线程注销图标并强制退出。
    """
    try:
        print("[app] quit via %s" % source, file=sys.stderr, flush=True)
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass

    threading.Timer(1.5, lambda: os._exit(0)).start()

    def _sequence():
        time.sleep(0.15)  # 让 DBus 方法回复先发出去
        tray = QUIT.get("tray")
        if tray is not None and hasattr(tray, "shutdown"):
            try:
                tray.shutdown()
            except Exception:
                pass
        time.sleep(0.35)  # 给面板处理 Unregistered 的时间
        os._exit(0)

    threading.Thread(target=_sequence, daemon=True).start()


def sh(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def config_path():
    for p in CFG_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def read_config():
    p = config_path()
    if not p:
        return ""
    with open(p, "r", errors="replace") as f:
        return f.read()


def save_yaml_top(updates):
    """在 YAML 顶层批量设置 {key: value}（跳过注释和缩进行），通过 root 权限写回。"""
    p = config_path() or "/usr/local/etc/mihomo/config.yaml"
    lines = read_config().splitlines()
    remaining = dict(updates)
    out = []
    for ln in lines:
        stripped = ln.lstrip()
        if not ln.startswith((" ", "\t")) and not stripped.startswith("#") and ":" in ln:
            k = ln.split(":", 1)[0].strip()
            if k in remaining:
                out.append(f"{k}: {remaining.pop(k)}")
                continue
        out.append(ln)
    for k, v in remaining.items():
        out.append(f"{k}: {v}")
    content = "\n".join(out) + "\n"

    r = subprocess.run(["sudo", "-n", "/usr/local/bin/clashctl", "write-config"],
                       input=content, text=True, capture_output=True, timeout=20)
    if r.returncode == 0:
        return p
    # 调试模式下如果当前用户本身有权限则退回直接写，否则抛出原错
    try:
        with open(p, "w") as f:
            f.write(content)
        return p
    except Exception:
        raise RuntimeError((r.stderr or r.stdout or "write-config failed").strip())


def get_mixed_port():
    try:
        with urlrequest.urlopen(API + "/configs", timeout=3) as r:
            d = json.loads(r.read())
        return d.get("mixed-port") or d.get("port") or 7890
    except Exception:
        for ln in read_config().splitlines():
            if not ln.startswith((" ", "\t")) and ln.startswith("mixed-port:"):
                try:
                    return int(ln.split(":", 1)[1].split("#", 1)[0].strip())
                except Exception:
                    pass
        return 7890


def core_rss():
    """mihomo 的 /connections.memory 有时是 0，用内核进程 RSS 兜底（取最大的那个）。"""
    rc, out = sh("ps -ax -o rss,command | grep '[m]ihomo' | sort -rn | head -1", 5)
    try:
        return int(out.strip().split()[0]) * 1024
    except Exception:
        return 0


def lan_ip():
    rc, out = sh("ifconfig -l", 5)
    ifaces = [i for i in out.split() if i and not i.startswith(("lo", "tun", "utun"))]
    for i in ifaces:
        rc, info = sh("ifconfig %s" % shlex.quote(i), 5)
        for ln in info.splitlines():
            ln = ln.strip()
            if ln.startswith("inet ") and not ln.startswith("inet 127."):
                return ln.split()[1]
    return ""


def sysproxy_state():
    rc, out = sh("gsettings get org.gnome.system.proxy mode 2>/dev/null")
    return rc == 0 and "manual" in out


def sysproxy_set(on):
    env_file = os.path.expanduser("~/.config/proxy.env")
    if on:
        port = get_mixed_port()
        for c in (
            "gsettings set org.gnome.system.proxy mode 'manual'",
            "gsettings set org.gnome.system.proxy.http host '127.0.0.1'",
            "gsettings set org.gnome.system.proxy.http port %d" % port,
            "gsettings set org.gnome.system.proxy.https host '127.0.0.1'",
            "gsettings set org.gnome.system.proxy.https port %d" % port,
            "gsettings set org.gnome.system.proxy.socks host '127.0.0.1'",
            "gsettings set org.gnome.system.proxy.socks port %d" % port,
        ):
            sh(c)
        os.makedirs(os.path.dirname(env_file), exist_ok=True)
        with open(env_file, "w") as f:
            f.write(
                "export http_proxy=http://127.0.0.1:%d\n"
                "export https_proxy=http://127.0.0.1:%d\n"
                "export all_proxy=socks5://127.0.0.1:%d\n"
                "export no_proxy=localhost,127.0.0.1,::1\n" % (port, port, port)
            )
    else:
        sh("gsettings set org.gnome.system.proxy mode 'none'")
        if os.path.exists(env_file):
            os.remove(env_file)


AUTOSTART_FILE = os.path.expanduser("~/.config/autostart/harbor.desktop")


def autostart_state():
    return os.path.isfile(AUTOSTART_FILE)


def autostart_set(on):
    if on:
        os.makedirs(os.path.dirname(AUTOSTART_FILE), exist_ok=True)
        with open(AUTOSTART_FILE, "w") as f:
            f.write(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Harbor\n"
                "Comment=Harbor 代理管理（后台驻留托盘）\n"
                "Exec=/usr/local/bin/harbor --minimized\n"
                "Icon=harbor\n"
                "Terminal=false\n"
                "X-GNOME-Autostart-enabled=true\n"
            )
    else:
        if os.path.exists(AUTOSTART_FILE):
            os.remove(AUTOSTART_FILE)


# 自定义端口贯通：Harbor 改端口后，把端口记到一个用户可读文件，
# Chromium 启动包装每次读它；Firefox 的 user.js 同步重写（下次启动生效）。
PORT_FILE = os.path.expanduser("~/.config/harbor/proxy-port")
FIREFOX_GLOB = os.path.expanduser("~/.config/mozilla/firefox/*.default-release")


def remember_port(port):
    try:
        os.makedirs(os.path.dirname(PORT_FILE), exist_ok=True)
        with open(PORT_FILE, "w") as f:
            f.write(str(int(port)))
    except Exception:
        pass
    _sync_firefox_port(int(port))


def _sync_firefox_port(port):
    import glob
    for prof in glob.glob(FIREFOX_GLOB):
        uj = os.path.join(prof, "user.js")
        try:
            with open(uj, "w") as f:
                f.write(
                    '// Harbor：让 Firefox 走本机 mihomo 代理（端口随 Harbor 设置）\n'
                    'user_pref("network.proxy.type", 1);\n'
                    'user_pref("network.proxy.http", "127.0.0.1");\n'
                    'user_pref("network.proxy.http_port", %d);\n'
                    'user_pref("network.proxy.ssl", "127.0.0.1");\n'
                    'user_pref("network.proxy.ssl_port", %d);\n'
                    'user_pref("network.proxy.socks", "127.0.0.1");\n'
                    'user_pref("network.proxy.socks_port", %d);\n'
                    'user_pref("network.proxy.socks_remote_dns", true);\n'
                    'user_pref("network.proxy.no_proxies_on", '
                    '"localhost, 127.0.0.1, ::1, 192.168.0.0/16, 10.0.0.0/8, 172.16.0.0/12");\n'
                    % (port, port, port)
                )
        except Exception:
            pass


def restart_core():
    rc, out = sh("sudo -n /usr/local/bin/clashctl restart 2>&1", 90)
    return rc == 0, out.strip()[-300:]


PROF_DIR = "/usr/local/etc/mihomo/profiles"
MANAGED_KEYS = ("bind-address", "external-controller", "external-ui", "external-ui-name",
                "secret", "mixed-port", "allow-lan", "external-controller-cors")


def clashctl(*args, stdin=None, timeout=90):
    r = subprocess.run(["sudo", "-n", "/usr/local/bin/clashctl", *args],
                       input=stdin, text=True, capture_output=True, timeout=timeout)
    return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()


def slugify(name):
    import re
    base = re.sub(r"[^0-9A-Za-z.\u4e00-\u9fff_-]+", "-", name or "").strip("-.")
    return (base or "profile")[:40]


def valid_profile_name(name):
    if not name or len(name) > 64:
        return False, "名称长度需在 1-64 个字符之间"
    if name.startswith((".", "-")) or ".." in name:
        return False, "名称不能以点或横杠开头，也不能包含 .."
    if any(ch in name for ch in ("/", "\\", "|")) or any(ord(ch) <= 32 or ord(ch) == 127 for ch in name):
        return False, "名称不能包含空格、斜杠或竖线(|)"
    return True, ""


def unique_slug(base):
    existing = {p["name"] for p in list_profiles()}
    if base not in existing:
        return base
    idx = 2
    while f"{base}-{idx}" in existing:
        idx += 1
    return f"{base}-{idx}"


def list_profiles():
    rc, out = clashctl("profile-list")
    items = []
    for ln in out.splitlines():
        parts = ln.split("|")
        if len(parts) == 2 and parts[0].strip():
            nm = parts[0].strip()
            items.append({"name": nm, "active": parts[1].strip() == "1", "info": load_profile_info(nm)})
    return items


def current_settings():
    port, lan = 7890, False
    for ln in read_config().splitlines():
        if ln.startswith("mixed-port:"):
            try:
                port = int(ln.split(":", 1)[1].split("#", 1)[0].strip())
            except Exception:
                pass
        if ln.startswith("allow-lan:"):
            lan = "true" in ln.lower()
    return port, lan


def compose_config(raw):
    """把订阅内容里由本应用管理的键去掉，再补上当前端口/面板/CORS 设置。"""
    port, lan = current_settings()
    out, skip_nested = [], False
    for ln in raw.splitlines():
        if ln.strip() and not ln.startswith((" ", "\t")):
            key = ln.split(":", 1)[0].strip() if ":" in ln else ""
            if key in MANAGED_KEYS:
                skip_nested = key == "external-controller-cors"
                continue
            skip_nested = False
        if skip_nested:
            continue
        out.append(ln)
    block = [
        "bind-address: '%s'" % ("0.0.0.0" if lan else "127.0.0.1"),
        "allow-lan: %s" % ("true" if lan else "false"),
        "mixed-port: %d" % port,
        "external-controller: 127.0.0.1:9090",
        "external-ui: ui",
        'secret: ""',
        "external-controller-cors:",
        '  allow-origins: ["*"]',
        "  allow-private-network: true",
        # TUN 抓到的是纯 IP 流量，必须嗅探 SNI 才能匹配域名规则
        "sniffer:",
        "  enable: true",
        "  sniff:",
        "    TLS:",
        "      ports: [443, 8443]",
        "    HTTP:",
        "      ports: [80, 8080-8880]",
        "      override-destination: true",
    ]
    return "\n".join(out).rstrip() + "\n\n" + "\n".join(block) + "\n"


def _validate_http_url(url):
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.netloc:
        raise ValueError("订阅链接必须以 http:// 或 https:// 开头")


UA_LIST = ("clash-verge/v2.0.0", "ClashX/1.0", "mihomo/1.19.31")


def _http_error_text(err):
    """把服务商返回的错误（常见是 JSON {"error": "..."}）变成人能看懂的一句话。"""
    try:
        raw = err.read().decode("utf-8", "replace").strip()
    except Exception:
        raw = ""
    msg = raw[:200]
    if raw.startswith("{"):
        try:
            d = json.loads(raw)
            for k in ("error", "message", "msg", "detail"):
                if isinstance(d.get(k), str) and d[k].strip():
                    msg = d[k].strip()
                    break
            if isinstance(d.get("code"), str) and d["code"] and d["code"] not in msg:
                msg = "%s（%s）" % (msg, d["code"])
        except Exception:
            msg = raw[:200]
    msg = " ".join(msg.split())
    if err.code in (401, 403) and ("登录" in msg or "登陆" in msg or "鉴权" in msg or "AUTH" in msg.upper()):
        msg += " —— 请到机场面板重新登录并复制最新的订阅链接（这条链接只允许登录/IP 鉴权过的地址访问）"
    return msg


def _download_once(url, timeout):
    last = None
    for ua in UA_LIST:
        req = urlrequest.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
        try:
            with urlrequest.urlopen(req, timeout=timeout) as r:
                body = r.read().decode("utf-8", "replace")
                headers = {str(k).lower(): str(v) for k, v in (r.headers.items() or [])}
            return body, headers
        except urlrequest.HTTPError as e:
            if e.code >= 500:
                last = RuntimeError("订阅服务器返回 HTTP %d（服务端错误，稍后重试）" % e.code)
                continue
            raise RuntimeError("订阅服务器返回 HTTP %d：%s" % (e.code, _http_error_text(e)))
        except Exception as e:
            last = e
            continue
    raise last if last else RuntimeError("订阅下载失败")


def download_subscription(url, timeout=90):
    """下载订阅，同时返回响应头；若开着 TUN 且节点失效导致失败，自动走 FIB1 直连重试一次。"""
    _validate_http_url(url)
    try:
        return _download_once(url, timeout)
    except Exception as first_err:
        if not tun_running() or not os.path.exists("/usr/sbin/setfib"):
            raise
        helper = (
            "import json,sys,urllib.request as u;"
            "r=u.urlopen(u.Request(sys.argv[1],headers={'User-Agent':'clash-verge/v2.0.0'}),timeout=45);"
            "print(json.dumps({'b':r.read().decode('utf-8','replace'),"
            "'h':{str(k).lower():str(v) for k,v in (r.headers.items() or [])}}))"
        )
        try:
            cp = subprocess.run(["/usr/sbin/setfib", "-F", "1", sys.executable, "-c", helper, url],
                                capture_output=True, text=True, timeout=50)
            if cp.returncode == 0 and cp.stdout.strip():
                d = json.loads(cp.stdout)
                return d["b"], d["h"]
        except Exception:
            pass
        raise first_err


def parse_userinfo(headers):
    raw = headers.get("subscription-userinfo") or headers.get("subscription-user-info") or ""
    info = {}
    for part in raw.replace(",", ";").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            k, v = k.strip().lower(), v.strip()
            try:
                info[k] = int(float(v))
            except Exception:
                pass
    return info


def save_profile_info(name, info):
    try:
        clashctl("profile-setinfo", name, stdin=json.dumps(info, ensure_ascii=False))
    except Exception:
        pass


def load_profile_info(name):
    # .info 文件是 root 写但 644 可读，直接读省一次 sudo 子进程；失败再回退 clashctl
    try:
        with open(os.path.join(PROF_DIR, name + ".info"), "r", errors="replace") as f:
            t = f.read().strip()
        if t:
            return json.loads(t)
    except Exception:
        pass
    try:
        rc, out = clashctl("profile-getinfo", name)
        if out.strip():
            return json.loads(out)
    except Exception:
        pass
    return {}


def validate_subscription(text):
    if any(k in text for k in ("proxies:", "proxy-groups:", "proxy-providers:")):
        return
    try:
        import base64
        s = text.strip()
        pad = s + "=" * ((4 - len(s) % 4) % 4)
        dec = base64.b64decode(pad[:4096], validate=False).decode("utf-8", "ignore")
        if any(p in dec for p in ("vmess://", "vless://", "ss://", "trojan://", "hysteria2://", "tuic://")):
            raise ValueError("该链接返回的是通用 Base64 节点列表，请复制 Clash / Mihomo 专用订阅链接")
    except ValueError:
        raise
    except Exception:
        pass
    raise ValueError("内容不像 Clash 订阅（缺少 proxies / proxy-groups）")


def activate_raw(raw):
    rc, out = clashctl("write-config", stdin=compose_config(raw))
    if rc != 0:
        raise RuntimeError(out or "写入配置失败")
    return restart_core()


def profile_add(url, name):
    raw, _hdrs = download_subscription(url)
    validate_subscription(raw)
    slug = unique_slug(slugify(name or urlparse_host(url)))
    rc, out = clashctl("profile-save", slug, stdin=raw)
    if rc != 0:
        raise RuntimeError(out or "保存配置失败")
    clashctl("profile-seturl", slug, stdin=url)
    save_profile_info(slug, parse_userinfo(_hdrs))
    ok, msg = activate_raw(raw)
    if ok:
        clashctl("profile-setactive", slug)
    return {"ok": ok, "name": slug, "msg": msg}


def urlparse_host(u):
    try:
        return urlparse(u).netloc or "subscription"
    except Exception:
        return "subscription"


def api_patch(path, payload):
    body = json.dumps(payload).encode()
    req = urlrequest.Request(API + path, data=body, method="PATCH",
                             headers={"Content-Type": "application/json"})
    with urlrequest.urlopen(req, timeout=5) as r:
        return r.status


def get_mode():
    try:
        with urlrequest.urlopen(API + "/configs", timeout=3) as r:
            return json.loads(r.read()).get("mode", "rule")
    except Exception:
        return "rule"


def tun_running():
    rc, out = sh("sudo -n /usr/local/bin/clashctl tun-state 2>/dev/null", 8)
    return out.strip().endswith("on")


def tun_start():
    if tun_running():
        return True, "already"
    # 注意：面板以普通用户运行，/usr/local/etc/harbor 是 root 目录，
    # 这里不能自己写 tun.json（会 PermissionError 13），交给 clashctl 生成。
    rc, out = sh("sudo -n /usr/local/bin/clashctl tun-start 2>&1", 90)
    return rc == 0, out


def tun_stop():
    rc, out = sh("sudo -n /usr/local/bin/clashctl tun-stop 2>&1", 30)
    return rc == 0, out


def group_delay(group, url="https://www.gstatic.com/generate_204", timeout=5000):
    from urllib.parse import quote
    api = "%s/group/%s/delay?timeout=%d&url=%s" % (API, quote(group), timeout, quote(url, safe=""))
    with urlrequest.urlopen(api, timeout=max(35, timeout // 1000 * 4)) as r:
        return json.loads(r.read())


TRAFFIC = {"up": 0, "down": 0, "t": 0}


def api_request(method, path, body=None):
    if not path.startswith("/"):
        return {"ok": False, "msg": "路径必须以 / 开头"}
    url = API + path
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urlrequest.Request(url, data=data, method=method, headers=headers)
    try:
        with urlrequest.urlopen(req, timeout=10) as r:
            raw = r.read() or b"{}"
            try:
                val = json.loads(raw)
            except Exception:
                val = raw.decode("utf-8", "replace")
            return {"ok": True, "data": val}
    except urlrequest.HTTPError as e:
        return {"ok": False, "code": e.code, "msg": "HTTP %d" % e.code}
    except Exception as e:
        return {"ok": False, "msg": str(e)[:200]}


def traffic_tick():
    """用 /connections 的累计字节差值算实时上下行（避开 WebKit 的 WebSocket/HTTP 卡死）。"""
    r = api_request("GET", "/connections")
    if not r.get("ok"):
        return {"ok": False, "msg": r.get("msg")}
    d = r.get("data") or {}
    conns = d.get("connections") or []
    tot_up = tot_down = 0
    for c in conns:
        u, dn = c.get("upload"), c.get("download")
        if isinstance(u, dict):
            u = u.get("total", 0)
        if isinstance(dn, dict):
            dn = dn.get("total", 0)
        if isinstance(u, (int, float)):
            tot_up += u
        if isinstance(dn, (int, float)):
            tot_down += dn
    now = time.time()
    up_s = down_s = 0
    if TRAFFIC["t"] > 0 and now > TRAFFIC["t"]:
        dt = max(0.2, now - TRAFFIC["t"])
        up_s = max(0, int((tot_up - TRAFFIC["up"]) / dt))
        down_s = max(0, int((tot_down - TRAFFIC["down"]) / dt))
    TRAFFIC.update({"up": tot_up, "down": tot_down, "t": now})
    return {"ok": True, "up": up_s, "down": down_s,
            "mem": d.get("memory") or 0,
            "conns": len(conns)}


LAN_NAME = "harbor-lan"
LAN_PORT_DEFAULT = 7892


def _strip_top_block(text, key):
    """删掉一个顶层 YAML 块（key: 及其缩进内容）。"""
    out, skipping = [], False
    for ln in text.splitlines():
        if ln and not ln.startswith((" ", "\t")) and not ln.lstrip().startswith("#"):
            skipping = (ln.split(":", 1)[0].strip() == key)
            if skipping:
                continue
        if skipping:
            continue
        out.append(ln)
    return "\n".join(out)


def config_lan():
    """返回 (是否开启, 端口)。以 config.yaml 里的 harbor-lan 监听器为准。"""
    text = read_config()
    if ("name: " + LAN_NAME) not in text and ("name: \"%s\"" % LAN_NAME) not in text:
        return False, LAN_PORT_DEFAULT
    port = LAN_PORT_DEFAULT
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        if ln.strip() != "- name: " + LAN_NAME and ln.strip() != '- name: "%s"' % LAN_NAME:
            continue
        for j in range(i + 1, len(lines)):
            if lines[j].strip().startswith("- "):      # 下一个监听器，停止
                break
            m = re.match(r"\s*port:\s*(\d+)", lines[j])
            if m:
                port = int(m.group(1))
                break
        break
    return True, port


def apply_lan(on, port=None):
    """开启/关闭局域网代理：独立监听器绑 0.0.0.0，本机 mixed-port 保持只监听 127.0.0.1。"""
    cur_on, cur_port = config_lan()
    port = int(port or cur_port or LAN_PORT_DEFAULT)
    if not (1024 < port < 65535):
        return False, "局域网端口范围需在 1025-65534"
    text = _strip_top_block(read_config(), "listeners")
    out = []
    for ln in text.splitlines():
        k = ln.split(":", 1)[0].strip()
        if not ln.startswith((" ", "\t")) and k == "allow-lan":
            out.append("allow-lan: %s" % ("true" if on else "false"))
            continue
        if not ln.startswith((" ", "\t")) and k == "bind-address":
            out.append("bind-address: '127.0.0.1'")
            continue
        out.append(ln)
    content = "\n".join(out).rstrip() + "\n"
    if on:
        content += (
            "\n# 局域网代理监听器（由 Harbor 管理，删除此段即关闭）\n"
            "listeners:\n"
            "  - name: %s\n"
            "    type: mixed\n"
            "    port: %d\n"
            "    listen: 0.0.0.0\n"
            "    udp: true\n" % (LAN_NAME, port)
        )
    rc, o = clashctl("write-config", stdin=content)
    if rc != 0:
        return False, (o or "写入配置失败")[-200:]
    ok, msg = restart_core()
    if not ok:
        return False, msg
    return True, ""


def ui_state():
    """一次调用返回面板所需的全部状态（合并 state + tun-state + /configs）。"""
    cfg = api_request("GET", "/configs")
    online = bool(cfg.get("ok"))
    cd = (cfg.get("data") or {}) if online else {}
    lan_on, lan_port = config_lan()
    return {
        "ok": True,
        "online": online,
        "sysproxy": sysproxy_state(),
        "autostart": autostart_state(),
        "lan": lan_ip(),
        "allow_lan": lan_on,
        "lan_port": lan_port,
        "port": cd.get("mixed-port") or cd.get("port") or get_mixed_port(),
        "mode": cd.get("mode") or "rule",
        "tun": tun_running(),
        "rss": core_rss(),
        "config": config_path() or "",
    }


def action(cmd, data):
    data = data or {}
    if cmd == "state":
        allow = False
        for ln in read_config().splitlines():
            if not ln.startswith((" ", "\t")) and ln.startswith("allow-lan:"):
                allow = "true" in ln.lower()
                break
        return {
            "ok": True,
            "sysproxy": sysproxy_state(),
            "autostart": autostart_state(),
            "lan": lan_ip(),
            "allow_lan": allow,
            "port": get_mixed_port(),
            "rss": core_rss(),
            "config": config_path() or "",
        }
    if cmd == "ui-state":
        return ui_state()
    if cmd == "autostart":
        try:
            autostart_set(bool(data.get("on")))
            return {"ok": True, "autostart": autostart_state()}
        except Exception as e:
            return {"ok": False, "msg": str(e)[:200]}
    if cmd == "api":
        method = str(data.get("method") or "GET").upper()
        if method not in ("GET", "PUT", "PATCH", "DELETE", "POST"):
            return {"ok": False, "msg": "不支持的方法"}
        return api_request(method, str(data.get("path") or ""), data.get("body"))
    if cmd == "traffic":
        return traffic_tick()

    if cmd == "delay":
        try:
            return {"ok": True, "delays": group_delay(str(data.get("group", "")))}
        except Exception as e:
            return {"ok": False, "msg": str(e)[:200]}
    if cmd == "clipboard":
        # 面板里打字有问题时的兜底：直接读系统剪贴板
        for c in ("xclip -selection clipboard -o 2>/dev/null", "xsel -b 2>/dev/null"):
            rc, out = sh(c, 5)
            if rc == 0 and out.strip():
                return {"ok": True, "text": out.strip()[:2000]}
        return {"ok": False, "msg": "剪贴板为空或读取失败"}

    if cmd == "mode":
        try:
            api_patch("/configs", {"mode": str(data.get("mode", "rule"))})
            return {"ok": True, "mode": get_mode()}
        except Exception as e:
            return {"ok": False, "msg": str(e)}
    if cmd == "tun":
        want = bool(data.get("on"))
        ok, msg = tun_start() if want else tun_stop()
        return {"ok": ok, "on": tun_running(), "msg": msg[:200]}
    if cmd == "tun-state":
        return {"ok": True, "on": tun_running()}
    if cmd == "quit":
        request_quit("bridge")
        return {"ok": True}
    if cmd == "profiles":
        return {"ok": True, "profiles": list_profiles()}
    if cmd == "profile-add":
        url = str(data.get("url", "")).strip()
        if not url:
            return {"ok": False, "msg": "缺少订阅链接"}
        try:
            return profile_add(url, str(data.get("name", "")).strip())
        except Exception as e:
            return {"ok": False, "msg": str(e)[:300]}
    if cmd == "profile-apply":
        name = str(data.get("name", "")).strip()
        rc, out = clashctl("profile-read", name)
        if rc != 0 or not out:
            return {"ok": False, "msg": "配置不存在"}
        try:
            ok, msg = activate_raw(out)
            if ok:
                clashctl("profile-setactive", name)
            return {"ok": ok, "msg": msg}
        except Exception as e:
            return {"ok": False, "msg": str(e)[:300]}
    if cmd == "profile-update":
        name = str(data.get("name", "")).strip()
        rc, url = clashctl("profile-geturl", name)
        url = url.strip()
        if not url:
            return {"ok": False, "msg": "这个配置没有记录订阅链接"}
        try:
            raw, hdrs = download_subscription(url)
            validate_subscription(raw)
            clashctl("profile-save", name, stdin=raw)
            save_profile_info(name, parse_userinfo(hdrs))
            rc, active = clashctl("profile-active")
            if active.strip() == name:
                ok, msg = activate_raw(raw)
                return {"ok": ok, "msg": msg}
            return {"ok": True, "msg": "已更新（未启用，切换后生效）"}
        except Exception as e:
            return {"ok": False, "msg": str(e)[:300]}
    if cmd == "profile-usage":
        name = str(data.get("name", "")).strip()
        rc, url = clashctl("profile-geturl", name)
        url = url.strip()
        if not url:
            return {"ok": False, "msg": "这个配置没有订阅链接"}
        try:
            _raw, hdrs = download_subscription(url)
            info = parse_userinfo(hdrs)
            save_profile_info(name, info)
            if not info:
                return {"ok": False, "msg": "订阅没有返回用量信息（服务商未提供）"}
            return {"ok": True, "info": info}
        except Exception as e:
            return {"ok": False, "msg": str(e)[:200]}
    if cmd == "profile-rename":
        old_name = str(data.get("from", "")).strip()
        new_name = str(data.get("to", "")).strip()
        if not old_name or not new_name:
            return {"ok": False, "msg": "缺少名称"}
        v_ok, v_msg = valid_profile_name(new_name)
        if not v_ok:
            return {"ok": False, "msg": v_msg}
        rc, out = clashctl("profile-rename", old_name, new_name)
        return {"ok": rc == 0, "msg": out.strip()[-200:], "name": new_name}
    if cmd == "profile-remove":
        name = str(data.get("name", "")).strip()
        rc, out = clashctl("profile-remove", name)
        return {"ok": rc == 0, "msg": out}
    if cmd == "_log":
        print("[ui]", data.get("msg", ""), file=sys.stderr, flush=True)
        return {"ok": True}
    if cmd == "tray-sync":
        return {"ok": True}
    if cmd == "sysproxy":
        sysproxy_set(not sysproxy_state() if data.get("toggle") else bool(data.get("on")))
        return {"ok": True, "sysproxy": sysproxy_state()}
    if cmd == "restart":
        ok, msg = restart_core()
        return {"ok": ok, "msg": msg}
    if cmd == "subscribe":
        url = str(data.get("url", "")).strip()
        if not url:
            return {"ok": False, "msg": "缺少订阅链接"}
        rc, out = sh("sudo -n /usr/local/bin/clash-sub %s 2>&1" % shlex.quote(url), 240)
        if rc == 0:
            # clash-sub 会用订阅内容整体覆盖配置，这里补回面板需要的跨源设置
            sh("sudo -n /usr/local/bin/clashctl fix-cors 2>&1")
            rc, out2 = restart_core()
            return {"ok": rc, "msg": (out.strip() + "\n" + out2).strip()[-400:]}
        return {"ok": False, "msg": out.strip()[-400:]}
    if cmd == "set-port":
        try:
            port = int(data.get("port"))
            if not (1024 < port < 65535):
                raise ValueError
        except Exception:
            return {"ok": False, "msg": "端口范围需在 1025-65534"}
        was_tun = tun_running()
        save_yaml_top({"mixed-port": port})
        ok, msg = restart_core()
        if ok and sysproxy_state():
            sysproxy_set(True)
        if ok and was_tun:
            tun_stop()
            tun_ok, tun_msg = tun_start()
            if not tun_ok:
                msg = (msg + "；TUN 重启失败: " + tun_msg).strip()
        if ok:
            remember_port(port)
        return {"ok": ok, "port": port, "msg": msg}
    if cmd == "set-lan":
        on = bool(data.get("on"))
        port = data.get("port")
        ok, msg = apply_lan(on, port)
        cur_on, cur_port = config_lan()
        return {"ok": ok, "lan": cur_on, "port": cur_port,
                "ip": lan_ip(), "msg": msg}
    if cmd == "set-lan-port":
        try:
            port = int(data.get("port"))
            if not (1024 < port < 65535):
                raise ValueError
        except Exception:
            return {"ok": False, "msg": "局域网端口范围需在 1025-65534"}
        was_on, _old = config_lan()
        if not was_on:
            return {"ok": False, "msg": "请先打开「局域网代理」"}
        ok, msg = apply_lan(True, port)
        cur_on, cur_port = config_lan()
        return {"ok": ok, "lan": cur_on, "port": cur_port,
                "ip": lan_ip(), "msg": msg}
    return {"ok": False, "msg": "未知操作"}


def make_tray(win, view=None, notify_ui=None, reload_ui=None):
    """面板托盘：优先 SNI（Xfce 4.20 只认这个），退回 AppIndicator / XEmbed。"""
    from gi.repository import Gtk, GLib

    def open_win(*_a):
        win.show()
        win.present()
        if view is not None:
            try:
                view.grab_focus()
            except Exception:
                pass

    def toggle_win(*_a):
        if win.get_visible() and win.is_active():
            win.hide()
        else:
            open_win()

    tray = None

    def refresh(emit=False, force=False):
        changed = False
        try:
            mode = get_mode()
            sysp = bool(sysproxy_state())
            tun = bool(tun_running())
            for it in items:
                old = it.get("state")
                if it.get("type") == "radio":
                    it["state"] = (it["id"] == {"rule": 3, "global": 4, "direct": 5}.get(mode))
                elif it["id"] == 7:
                    it["state"] = sysp
                elif it["id"] == 8:
                    it["state"] = tun
                if it.get("state") != old:
                    changed = True
            if emit and (changed or force) and tray is not None and hasattr(tray, "bump"):
                GLib.idle_add(lambda: (tray.bump(), False)[1])
        except Exception:
            pass
        return changed

    def run_bg(fn):
        def _worker():
            try:
                fn()
            finally:
                refresh(emit=True, force=True)
                if notify_ui:
                    notify_ui()
        threading.Thread(target=_worker, daemon=True).start()

    items = [
        {"id": 1, "label": "打开 Harbor", "callback": open_win},
        {"id": 2, "type": "separator"},
        {"id": 3, "label": "规则模式", "type": "radio", "state": False,
         "callback": lambda: run_bg(lambda: action("mode", {"mode": "rule"}))},
        {"id": 4, "label": "全局模式", "type": "radio", "state": False,
         "callback": lambda: run_bg(lambda: action("mode", {"mode": "global"}))},
        {"id": 5, "label": "直连模式", "type": "radio", "state": False,
         "callback": lambda: run_bg(lambda: action("mode", {"mode": "direct"}))},
        {"id": 6, "type": "separator"},
        {"id": 7, "label": "系统代理", "type": "check", "state": False,
         "callback": lambda: run_bg(lambda: action("sysproxy", {"toggle": True}))},
        {"id": 8, "label": "TUN 透明代理", "type": "check", "state": False,
         "callback": lambda: run_bg(lambda: action("tun", {"on": not tun_running()}))},
        {"id": 9, "type": "separator"},
        {"id": 10, "label": "重启内核",
         "callback": lambda: run_bg(restart_core)},
        # 注意：id 必须保持稳定。Xfce 面板会缓存菜单布局，若 id 变了，
        # 旧布局里"退出"按钮点下去会落到新 id 的"刷新界面"上（表现为点了没用）。
        {"id": 11, "label": "退出", "callback": lambda: request_quit("tray")},
        # 旧版本菜单缓存里 12 是"退出"：保留一个隐藏别名，避免点旧菜单没反应
        {"id": 12, "label": "退出", "visible": False,
         "callback": lambda: request_quit("tray-legacy")},
        {"id": 13, "label": "刷新界面", "callback": lambda: reload_ui and reload_ui()},
    ]

    # 1) 自带的 SNI 实现
    try:
        sys.path.insert(0, HERE)
        import sni, time
        tray = sni.Tray(items, on_activate=toggle_win,
                        on_about_to_show=lambda: refresh(emit=False), icon="harbor")
        tray._harbor_refresh = lambda force=False: refresh(emit=True, force=force)

        def _watch():
            time.sleep(0.5)
            refresh(emit=True, force=True)
            while True:
                time.sleep(6)
                refresh(emit=True, force=False)

        threading.Thread(target=_watch, daemon=True).start()
        print("[tray] 使用内置 SNI", file=sys.stderr, flush=True)
        return tray
    except Exception as e:
        print("[tray] SNI 失败: %s" % e, file=sys.stderr, flush=True)

    # 2) AppIndicator（若系统里有）
    try:
        import gi
        gi.require_version("AppIndicator3", "0.1")
        from gi.repository import AppIndicator3
        menu = Gtk.Menu()
        sync_menu(menu, items, refresh, open_win)
        ind = AppIndicator3.Indicator.new("harbor", "preferences-system-network-proxy",
                                          AppIndicator3.IndicatorCategory.APPLICATION_STATUS)
        ind.set_menu(menu)
        ind.set_status(AppIndicator3.IndicatorStatus.ACTIVE)
        tray = ind
        return ind
    except Exception as e:
        print("[tray] AppIndicator 不可用: %s" % e, file=sys.stderr, flush=True)

    # 3) 老式 XEmbed
    icon = Gtk.StatusIcon.new_from_icon_name("harbor")
    icon.set_tooltip_text("Harbor")
    menu = Gtk.Menu()
    sync_menu(menu, items, refresh, open_win)
    icon.connect("popup-menu", lambda _i, b, t: (refresh(), menu.show_all(),
                                                  menu.popup(None, None, Gtk.StatusIcon.position_menu, _i, b, t)))
    icon.connect("activate", open_win)
    icon.set_visible(True)
    return icon


def sync_menu(menu, items, refresh, open_win):
    """把 items 定义转成 Gtk.Menu（AppIndicator / StatusIcon 回退用）。"""
    from gi.repository import Gtk
    group = None
    for it in items:
        if it.get("type") == "separator":
            menu.append(Gtk.SeparatorMenuItem())
            continue
        if it.get("type") == "radio":
            w = Gtk.RadioMenuItem(label=it["label"], group=group)
            if group is None:
                group = w
        elif it.get("type") == "check":
            w = Gtk.CheckMenuItem(label=it["label"])
        else:
            w = Gtk.MenuItem(label=it["label"])
        cb = it.get("callback")
        if cb:
            w.connect("activate", lambda _w, c=cb: c())
        menu.append(w)


def run_native_gui():
    """原生 GTK 界面（默认）。不再依赖 WebKit 的渲染/网络。"""
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, Gio
    sys.path.insert(0, HERE)
    import ui_gtk

    minimized = "--minimized" in sys.argv
    state = {"win": None, "ui": None, "tray": None, "first": True}

    app = Gtk.Application(application_id="org.harbor.app",
                          flags=Gio.ApplicationFlags.FLAGS_NONE)

    def _quit_impl():
        try:
            app.quit()
        except Exception:
            pass

    QUIT["fn"] = _quit_impl

    def build(a, show=True):
        win = Gtk.Window(application=a, title="Harbor")
        win.set_default_size(1080, 740)
        win.set_position(Gtk.WindowPosition.CENTER)
        try:
            win.set_icon_name("harbor")
        except Exception:
            pass
        for ic in ("/usr/local/share/icons/hicolor/scalable/apps/harbor.svg",):
            try:
                win.set_icon_from_file(ic)
                break
            except Exception:
                continue
        ui = ui_gtk.NativeUI(win, action, request_quit)
        state["ui"] = ui
        remember_port(get_mixed_port())
        state["tray"] = make_tray(
            win, view=None,
            notify_ui=lambda: GLib.idle_add(ui.reload_all),
            reload_ui=lambda: GLib.idle_add(ui.reload_all),
        )
        QUIT["tray"] = state["tray"]
        win.connect("delete-event", lambda w, e: (w.hide(), True)[1])
        # 关键：即使以 --minimized 启动也要 show_all 一次，否则窗口是空的（黑屏）
        win.show_all()
        if not show:
            win.hide()
        return win

    def on_activate(a):
        first = state["first"]
        state["first"] = False
        if state["win"] is None:
            state["win"] = build(a, show=not (first and minimized))
            if first and minimized:
                return
        state["win"].show()
        state["win"].present()
        try:
            if not state["win"].get_size()[0] or state["win"].get_size()[0] < 900:
                state["win"].resize(1080, 740)
        except Exception:
            pass

    app.connect("activate", on_activate)
    app.run(sys.argv[:1])


if __name__ == "__main__":
    run_native_gui()
