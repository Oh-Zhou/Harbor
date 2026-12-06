#!/usr/bin/env python3
"""Harbor 原生 GTK3 界面（美化版）。

替代内嵌 WebKit 的方案：部分 FreeBSD/NVIDIA 环境下 WebKitGTK 只画第一帧，
之后 DOM 变化不重绘（打字、数值更新都看不见）。GTK 自己的绘制是正常的，
所以这里用纯 GTK 控件重建面板，并直接复用 app.action() 后端。

视觉规范与网页版一致：深色卡片 + 圆角 + 主色 #4f8cff。
"""
import datetime
import threading

import cairo
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib, Pango, Gdk  # noqa: E402

# ---------------------------------------------------------------- 样式
CSS = """
window {
  background-color: #111318; color: #e8eaf0;
  font-family: "Noto Sans CJK SC", "Noto Sans", "Sans"; font-size: 13px;
}
/* 侧栏 */
.sidebar { background-color: #191c23; border-right: 1px solid #232833; }
.sidebar row {
  padding: 9px 12px; margin: 2px 8px; border-radius: 10px;
  min-height: 22px; color: #8e96a8;
}
.sidebar row:hover { background-color: #232833; color: #e8eaf0; }
.sidebar row:selected { background-color: rgba(79,140,255,.16); color: #cfe0ff; }
.sidebar row:selected label { color: #cfe0ff; }
.brand { font-size: 15px; font-weight: 700; color: #e8eaf0; }
.brand-icon { color: #4f8cff; font-size: 17px; }
.nav-icon { color: #6b7386; font-size: 14px; }
.sidebar row:selected .nav-icon { color: #7fb0ff; }
/* 卡片 / 面板 */
.card, .panel {
  background-color: #1d2129; border: 1px solid #2b313d; border-radius: 14px;
  box-shadow: 0 1px 2px rgba(0,0,0,.30);
}
.card-title { color: #8e96a8; font-size: 12px; }
.card-value { font-size: 22px; font-weight: 700; color: #e8eaf0; }
.kpi-icon { font-size: 15px; }
.kpi-up { color: #2fbf71; } .kpi-dn { color: #4f8cff; }
.kpi-mem { color: #8b5cf6; } .kpi-conn { color: #f3b34c; }
.h2 { font-size: 13px; font-weight: 600; color: #c9d0de; }
.mut { color: #8e96a8; font-size: 12px; }
/* 状态胶囊 */
.chip {
  border-radius: 999px; padding: 3px 10px; font-size: 11px;
  background-color: rgba(79,140,255,.18); color: #cfe0ff;
  border: 1px solid rgba(79,140,255,.35);
}
.chip.ok { background-color: rgba(47,191,113,.14); color: #8ce0b0; border-color: rgba(47,191,113,.35); }
.chip.off { background-color: rgba(239,83,80,.14); color: #f19593; border-color: rgba(239,83,80,.4); }
.chip.busy { background-color: rgba(243,179,76,.14); color: #f3c579; border-color: rgba(243,179,76,.4); }
/* 按钮 */
button {
  border-radius: 9px; padding: 6px 13px;
  background-color: #1d2129; color: #e8eaf0; border: 1px solid #2b313d;
  box-shadow: none;
}
button:hover { background-color: #232833; border-color: #3d4658; }
button:active { background-color: #2a3140; }
button:disabled { color: #596074; background-color: #191c23; }
button.primary {
  background-image: linear-gradient(135deg, #4f8cff, #6a5cff);
  border-color: #4f8cff; color: #ffffff; font-weight: 600;
}
button.primary:hover { background-image: linear-gradient(135deg, #6a9dff, #7d6dff); }
button.flat { background-color: transparent; border-color: transparent; color: #8e96a8; padding: 4px 8px; }
button.flat:hover { background-color: #232833; color: #e8eaf0; }
/* 分段模式控件 */
.seg { background-color: #1d2129; border: 1px solid #2b313d; border-radius: 10px; padding: 3px; }
.seg button {
  border: none; background-color: transparent; border-radius: 8px;
  padding: 5px 14px; color: #8e96a8; box-shadow: none;
}
.seg button:hover { background-color: #232833; color: #e8eaf0; }
.seg button:checked { background-color: #4f8cff; color: #ffffff; font-weight: 600; }
/* 输入框 */
entry {
  border-radius: 9px; background-color: #232833; color: #e8eaf0;
  border: 1px solid #2b313d; padding: 7px 12px; caret-color: #4f8cff;
}
entry:focus { border-color: #4f8cff; }
entry selection { background-color: #4f8cff; color: #ffffff; }
/* 开关 */
switch {
  border-radius: 999px; background-color: #333a47; border: 1px solid #3d4658;
  min-width: 42px; min-height: 23px;
}
switch:checked { background-color: #4f8cff; border-color: #4f8cff; }
switch slider {
  border-radius: 999px; background-color: #ffffff;
  min-width: 17px; min-height: 17px; margin: 2px;
  box-shadow: 0 1px 2px rgba(0,0,0,.4);
}
/* 进度条 */
progressbar trough { min-height: 6px; border-radius: 3px; background-color: #2a3142; border: none; }
progressbar progress {
  min-height: 6px; border-radius: 3px; border: none;
  background-image: linear-gradient(90deg, #4f8cff, #22d3ee);
}
/* 节点 chips */
.node {
  padding: 5px 11px; border-radius: 9px;
  border: 1px solid #2b313d; background-color: #232833; color: #e8eaf0;
  box-shadow: none;
}
.node:hover { border-color: #41506b; background-color: #2a3140; }
.node:checked { border-color: #4f8cff; background-color: rgba(79,140,255,.16); }
.delay-ok { color: #2fbf71; } .delay-warn { color: #f3b34c; } .delay-bad { color: #ef5350; }
.grpname { font-weight: 600; color: #e8eaf0; }
.tag { color: #8e96a8; font-size: 10.5px; border: 1px solid #2b313d; border-radius: 7px; padding: 1px 6px; }
/* 滚动条 */
scrollbar { background-color: transparent; }
scrollbar trough { background-color: transparent; border: none; }
scrollbar slider { background-color: #333a47; border-radius: 999px; min-width: 6px; min-height: 6px; margin: 2px; }
scrollbar slider:hover { background-color: #41506b; }
/* 其它 */
separator { background-color: #232833; min-height: 1px; }
.lg-dn { color: #4f8cff; } .lg-up { color: #2fbf71; }
"""

ACC = (0.31, 0.55, 1.0)     # #4f8cff
GRN = (0.18, 0.75, 0.44)    # #2fbf71


def fmt_speed(n):
    n = int(n or 0)
    if n < 1024:
        return "%d B/s" % n
    if n < 1048576:
        return "%.1f KB/s" % (n / 1024.0)
    return "%.2f MB/s" % (n / 1048576.0)


def fmt_size(b):
    b = int(b or 0)
    if b <= 0:
        return "-"
    if b >= 1024 ** 3:
        return "%.1f GB" % (b / 1024.0 ** 3)
    if b >= 1024 ** 2:
        return "%.0f MB" % (b / 1024.0 ** 2)
    return "%.0f KB" % (b / 1024.0)


def fmt_bytes(b):
    b = float(b or 0)
    if b >= 1024 ** 4:
        return "%.2f TB" % (b / 1024.0 ** 4)
    if b >= 1024 ** 3:
        return "%.1f GB" % (b / 1024.0 ** 3)
    if b >= 1024 ** 2:
        return "%.0f MB" % (b / 1024.0 ** 2)
    return "%.0f KB" % (b / 1024.0)


def delay_class(ms):
    if ms is None:
        return None
    if ms <= 0:
        return "delay-bad"
    if ms < 250:
        return "delay-ok"
    if ms < 600:
        return "delay-warn"
    return "delay-bad"


class NativeUI:
    def __init__(self, win, action, request_quit):
        self.win = win
        self.action = action
        self.request_quit = request_quit
        self.hist = []          # [(up, down), ...] 最近 60 个采样
        self.delays = {}        # 节点名 -> ms
        self.mode = "rule"
        self.profiles = []
        self.groups = []
        self.sys_on = False
        self.tun_on = False
        self.auto_on = False
        self.lan_on = False
        self.expanded = {}      # 组名 -> bool
        self._build_css()
        self._build()

    # ---------------------------------------------------------------- helpers
    def _build_css(self):
        try:
            p = Gtk.CssProvider()
            p.load_from_data(CSS.encode())
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        except Exception:
            pass

    def call(self, cmd, data, cb):
        """后台线程执行 action，结果回主线程。"""
        def worker():
            try:
                res = self.action(cmd, data)
            except Exception as e:
                res = {"ok": False, "msg": str(e)}
            if cb is not None:
                GLib.idle_add(lambda: (cb(res), False)[1])
        threading.Thread(target=worker, daemon=True).start()

    @staticmethod
    def label(text="", cls=None, size=None):
        lb = Gtk.Label(label=text)
        lb.set_xalign(0)
        if cls:
            for c in cls.split():
                lb.get_style_context().add_class(c)
        if size:
            lb.override_font(Pango.FontDescription(size))
        return lb

    @staticmethod
    def panel(cls="panel", spacing=6, pad=14):
        """GTK3 里 GtkBox 不画背景，用 EventBox 承载卡片/面板背景。"""
        eb = Gtk.EventBox()
        eb.get_style_context().add_class(cls)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
        box.set_margin_top(pad - 2)
        box.set_margin_bottom(pad - 2)
        box.set_margin_start(pad)
        box.set_margin_end(pad)
        eb.add(box)
        return eb, box

    @staticmethod
    def btn(text, cb, cls=None):
        b = Gtk.Button(label=text)
        if cls:
            for c in cls.split():
                b.get_style_context().add_class(c)
        b.connect("clicked", lambda _w: cb())
        return b

    def _set_status(self, kind, text):
        ctx = self.chip_status.get_style_context()
        for c in ("ok", "off", "busy"):
            ctx.remove_class(c)
        if kind != "ok":
            ctx.add_class(kind)
        self.chip_status.set_text(text)

    # ---------------------------------------------------------------- layout
    def _build(self):
        self.win.set_size_request(980, 680)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.win.add(root)

        # 顶栏
        top = Gtk.Box(spacing=12)
        top.set_margin_top(14)
        top.set_margin_bottom(8)
        top.set_margin_start(18)
        top.set_margin_end(18)
        self.title = self.label("概览", None, "16")
        top.pack_start(self.title, False, False, 0)
        self.chip_status = self.label("检测中…", "chip")
        top.pack_start(self.chip_status, False, False, 0)
        top.pack_start(Gtk.Box(), True, True, 0)

        seg_eb = Gtk.EventBox()
        seg_eb.get_style_context().add_class("seg")
        mode_box = Gtk.Box(spacing=2)
        seg_eb.add(mode_box)
        self.mode_btns = {}
        for key, text in (("rule", "规则"), ("global", "全局"), ("direct", "直连")):
            b = Gtk.ToggleButton(label=text)
            b.connect("clicked", lambda _w, k=key: self.set_mode(k))
            mode_box.pack_start(b, False, False, 0)
            self.mode_btns[key] = b
        top.pack_start(seg_eb, False, False, 0)
        top.pack_start(self.btn("重启内核", self.restart_core), False, False, 0)
        root.pack_start(top, False, False, 0)

        body = Gtk.Box(spacing=0)
        root.pack_start(body, True, True, 0)

        # 侧栏
        side_eb = Gtk.EventBox()
        side_eb.get_style_context().add_class("sidebar")
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        side_eb.add(side)
        side.set_size_request(200, -1)
        brand = Gtk.Box(spacing=8)
        brand.set_margin_top(14)
        brand.set_margin_bottom(12)
        brand.set_margin_start(16)
        brand.pack_start(self.label("⚓", "brand-icon"), False, False, 0)
        brand.pack_start(self.label("Harbor", "brand"), False, False, 0)
        side.pack_start(brand, False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.set_hexpand(True)
        self.listbox.set_activate_on_single_click(True)
        pages = [("⌂", "概览", "ov"), ("⇄", "代理", "px"),
                 ("⤓", "订阅", "sub"), ("⚙", "设置", "cfg")]
        for icon, text, key in pages:
            row = Gtk.ListBoxRow()
            row.set_size_request(-1, 40)
            box = Gtk.Box(spacing=10)
            box.set_margin_top(2)
            box.set_margin_bottom(2)
            box.pack_start(self.label(icon, "nav-icon"), False, False, 0)
            box.pack_start(self.label(text), False, False, 0)
            row.add(box)
            row.page_key = key
            self.listbox.add(row)
        self.listbox.connect("row-selected", self._on_nav)
        side.pack_start(self.listbox, False, False, 0)
        side.pack_start(Gtk.Box(), True, True, 0)
        self.foot = self.label("…", "mut")
        self.foot.set_margin_start(16)
        self.foot.set_margin_bottom(12)
        side.pack_start(self.foot, False, False, 0)
        body.pack_start(side_eb, False, False, 0)

        # 页面
        self.stack.add_named(self._page_overview(), "ov")
        self.stack.add_named(self._page_proxies(), "px")
        self.stack.add_named(self._page_subs(), "sub")
        self.stack.add_named(self._page_settings(), "cfg")
        body.pack_start(self.stack, True, True, 0)

        self.listbox.select_row(self.listbox.get_row_at_index(0))
        self.win.connect("key-press-event", self._on_key)
        GLib.timeout_add(1000, self.tick_traffic)
        GLib.timeout_add(5000, self.tick_state)
        GLib.timeout_add(100, lambda: (self.refresh_state(), False)[1])

    def _on_key(self, _w, ev):
        try:
            ctrl = bool(ev.state & Gdk.ModifierType.CONTROL_MASK)
            if not ctrl:
                return False
            m = {Gdk.KEY_1: 0, Gdk.KEY_2: 1, Gdk.KEY_3: 2, Gdk.KEY_4: 3}.get(ev.keyval)
            if m is not None:
                self.listbox.select_row(self.listbox.get_row_at_index(m))
                return True
            if ev.keyval in (Gdk.KEY_q, Gdk.KEY_Q):
                self.request_quit("hotkey")
                return True
        except Exception:
            pass
        return False

    def _on_nav(self, _lb, row):
        if row is None:
            return
        key = row.page_key
        titles = {"ov": "概览", "px": "代理", "sub": "订阅", "cfg": "设置"}
        self.title.set_text(titles.get(key, ""))
        self.stack.set_visible_child_name(key)
        if key == "px":
            self.refresh_groups()
        elif key == "sub":
            self.refresh_profiles()
        elif key == "cfg":
            self.refresh_state()

    # ---------------------------------------------------------------- 概览
    def _kcard(self, title, icon, icon_cls):
        eb, box = self.panel("card", spacing=4, pad=16)
        head = Gtk.Box(spacing=6)
        head.pack_start(self.label(icon, "kpi-icon " + icon_cls), False, False, 0)
        head.pack_start(self.label(title, "card-title"), False, False, 0)
        box.pack_start(head, False, False, 0)
        val = self.label("-", "card-value")
        box.pack_start(val, False, False, 0)
        return eb, val

    def _page_overview(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(6)
        page.set_margin_bottom(16)
        page.set_margin_start(16)
        page.set_margin_end(16)

        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        grid.set_column_homogeneous(True)
        c1, self.lb_up = self._kcard("上传", "↑", "kpi-up")
        c2, self.lb_dn = self._kcard("下载", "↓", "kpi-dn")
        c3, self.lb_mem = self._kcard("内存", "▤", "kpi-mem")
        c4, self.lb_conn = self._kcard("连接数", "⇄", "kpi-conn")
        for i, c in enumerate((c1, c2, c3, c4)):
            c.set_hexpand(True)
            grid.attach(c, i, 0, 1, 1)
        page.pack_start(grid, False, False, 0)

        chart_eb, chart_panel = self.panel("panel", spacing=8)
        head = Gtk.Box(spacing=8)
        head.pack_start(self.label("实时流量", "h2"), False, False, 0)
        head.pack_start(Gtk.Box(), True, True, 0)
        head.pack_start(self.label("●", "lg-dn"), False, False, 0)
        self.lb_leg_dn = self.label("下载 0 B/s", "mut")
        head.pack_start(self.lb_leg_dn, False, False, 0)
        head.pack_start(self.label("●", "lg-up"), False, False, 0)
        self.lb_leg_up = self.label("上传 0 B/s", "mut")
        head.pack_start(self.lb_leg_up, False, False, 0)
        chart_panel.pack_start(head, False, False, 0)
        self.area = Gtk.DrawingArea()
        self.area.set_size_request(-1, 160)
        self.area.connect("draw", self._draw_chart)
        chart_panel.pack_start(self.area, False, False, 0)
        page.pack_start(chart_eb, False, False, 0)

        sw_eb, sw_panel = self.panel("panel", spacing=6)
        sw_panel.pack_start(self.label("快捷开关", "h2"), False, False, 0)
        self.sw_sys = self._switch_row("系统代理（GTK 应用 + 终端环境变量）", sw_panel,
                                       self.toggle_sysproxy)
        sw_panel.pack_start(Gtk.Separator(), False, False, 0)
        self.sw_tun = self._switch_row("TUN 透明代理（FreeBSD：自动接管路由）", sw_panel,
                                       self.toggle_tun)
        page.pack_start(sw_eb, False, False, 0)
        page.pack_start(Gtk.Box(), True, True, 0)
        return page

    def _switch_row(self, text, parent, cb):
        row = Gtk.Box(spacing=10)
        row.set_margin_top(2)
        row.set_margin_bottom(2)
        row.pack_start(self.label(text), True, True, 0)
        sw = Gtk.Switch()
        sw.set_valign(Gtk.Align.CENTER)
        sw.connect("state-set", lambda _w, state: (cb(state), True)[1])
        row.pack_start(sw, False, False, 0)
        parent.pack_start(row, False, False, 0)
        return sw

    def _draw_chart(self, area, cr):
        w = area.get_allocated_width()
        h = area.get_allocated_height()
        cr.set_source_rgb(0.086, 0.098, 0.125)   # 略深于面板的内嵌底色
        cr.paint()
        cr.set_line_width(1)
        cr.set_source_rgba(1, 1, 1, 0.05)
        for i in range(1, 4):
            y = h * i / 4.0
            cr.move_to(0, y)
            cr.line_to(w, y)
            cr.stroke()
        if len(self.hist) < 2:
            return False
        mx = max(1024, max(max(u, d) for u, d in self.hist))
        n = len(self.hist)

        def series(idx, rgb):
            pts = [(i / (n - 1) * w, h - 6 - (pair[idx] / mx) * (h - 18))
                   for i, pair in enumerate(self.hist)]
            grad = cairo.LinearGradient(0, 0, 0, h)
            grad.add_color_stop_rgba(0, *rgb, 0.34)
            grad.add_color_stop_rgba(1, *rgb, 0.02)
            cr.set_source(grad)
            cr.move_to(pts[0][0], h - 3)
            for x, y in pts:
                cr.line_to(x, y)
            cr.line_to(pts[-1][0], h - 3)
            cr.close_path()
            cr.fill()
            cr.set_source_rgba(*rgb, 1.0)
            cr.set_line_width(2)
            cr.set_line_join(cairo.LINE_JOIN_ROUND)
            cr.move_to(pts[0][0], pts[0][1])
            for x, y in pts[1:]:
                cr.line_to(x, y)
            cr.stroke()

        series(1, ACC)   # 下载
        series(0, GRN)   # 上传
        return False

    # ---------------------------------------------------------------- 代理
    def _page_proxies(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.set_margin_top(6)
        page.set_margin_bottom(16)
        page.set_margin_start(16)
        page.set_margin_end(16)
        head = Gtk.Box(spacing=8)
        head.pack_start(self.label("代理组", "h2"), False, False, 0)
        head.pack_start(Gtk.Box(), True, True, 0)
        head.pack_start(self.btn("全部展开/收起", self.toggle_all_groups), False, False, 0)
        self.bt_delay = self.btn("测全部延迟", self.test_all_groups, "primary")
        head.pack_start(self.bt_delay, False, False, 0)
        page.pack_start(head, False, False, 0)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.grp_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        sw.add(self.grp_box)
        page.pack_start(sw, True, True, 0)
        return page

    def refresh_groups(self):
        def done(res):
            if not isinstance(res, dict) or not res.get("ok"):
                return
            data = res.get("data") or {}
            self._render_groups(data.get("proxies") or {})
        self.call("api", {"path": "/proxies", "method": "GET"}, done)

    def _render_groups(self, proxies):
        for ch in list(self.grp_box.get_children()):
            self.grp_box.remove(ch)
        groups = [g for g in proxies.values()
                  if g.get("all") and g["all"] and g.get("name") != "GLOBAL"]
        self.groups = groups
        bodies = {}
        if not groups:
            self.grp_box.pack_start(self.label("还没有代理组（先去订阅页导入）", "mut"),
                                    False, False, 0)
            self.grp_box.show_all()
            return
        for g in groups:
            name = g["name"]
            holder_eb, holder = self.panel("panel", spacing=0, pad=0)
            head = Gtk.Box(spacing=8)
            head.set_margin_top(10)
            head.set_margin_bottom(10)
            head.set_margin_start(12)
            head.set_margin_end(12)
            open_now = bool(self.expanded.get(name))
            arrow = Gtk.Button(label="▾" if open_now else "▸")
            arrow.get_style_context().add_class("flat")
            head.pack_start(arrow, False, False, 0)
            head.pack_start(self.label(name, "grpname"), False, False, 0)
            head.pack_start(self.label(g.get("type", ""), "tag"), False, False, 0)
            head.pack_start(Gtk.Box(), True, True, 0)
            head.pack_start(self.label("当前 " + str(g.get("now") or "-"), "mut"),
                            False, False, 0)
            head.pack_start(self.label("%d 个" % len(g["all"]), "mut"), False, False, 0)
            best = None
            for nm in g["all"]:
                d = self.delays.get(nm)
                if isinstance(d, int) and d > 0 and (best is None or d < best):
                    best = d
            if best is not None:
                head.pack_start(self.label("最快 %dms" % best, delay_class(best)),
                                False, False, 0)
            tbtn = self.btn("测速", lambda: None)
            tbtn.connect("clicked", lambda _w, nm=name, bt=tbtn: self.test_group_ui(nm, bt))
            head.pack_start(tbtn, False, False, 0)
            holder.pack_start(head, False, False, 0)

            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            body.set_margin_bottom(12)
            body.set_margin_start(12)
            body.set_margin_end(12)
            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_max_children_per_line(8)
            flow.set_column_spacing(7)
            flow.set_row_spacing(7)
            for nm in g["all"]:
                b = Gtk.ToggleButton()
                b.get_style_context().add_class("node")
                b.set_active(nm == g.get("now"))
                hb = Gtk.Box(spacing=6)
                hb.pack_start(self.label(nm), False, False, 0)
                d = self.delays.get(nm)
                if d is not None:
                    hb.pack_start(self.label("超时" if d <= 0 else "%dms" % d,
                                             delay_class(d)), False, False, 0)
                b.add(hb)
                b.connect("toggled", lambda w, grp=name, node=nm: self.select_node(w, grp, node))
                flow.add(b)
            body.pack_start(flow, False, False, 0)
            body.set_visible(open_now)
            holder.pack_start(body, False, False, 0)

            def on_toggle(_w, gname=name, arrow_w=arrow, body_w=body):
                want = not bool(self.expanded.get(gname))
                self.expanded[gname] = want
                arrow_w.set_label("▾" if want else "▸")
                body_w.set_visible(want)
                if want:
                    body_w.show_all()

            arrow.connect("clicked", on_toggle)
            self.grp_box.pack_start(holder_eb, False, False, 0)
            bodies[name] = body
        self.grp_box.show_all()
        for gname, body_w in bodies.items():
            body_w.set_visible(bool(self.expanded.get(gname)))

    def toggle_all_groups(self):
        want = not any(self.expanded.values()) if self.expanded else True
        for g in self.groups:
            self.expanded[g["name"]] = want
        self._render_groups({g["name"]: g for g in self.groups})

    def select_node(self, widget, group, name):
        if not widget.get_active():
            return
        def done(res):
            if res.get("ok"):
                self.refresh_groups()
        self.call("api", {"path": "/proxies/" + group, "method": "PUT",
                          "body": {"name": name}}, done)

    def test_group_ui(self, name, button):
        button.set_label("测速中…")
        button.set_sensitive(False)

        def done(res):
            button.set_sensitive(True)
            if res.get("ok") and isinstance(res.get("delays"), dict) and res["delays"]:
                button.set_label("测速")
                self.delays.update(res["delays"])
                self.expanded[name] = True
                self._render_groups({g["name"]: g for g in self.groups})
            else:
                button.set_label("测速失败")
                GLib.timeout_add(2500, lambda: (button.set_label("测速"), False)[1])
        self.call("delay", {"group": name}, done)

    def test_group(self, name, expand=True):
        def done(res):
            if res.get("ok") and isinstance(res.get("delays"), dict):
                self.delays.update(res["delays"])
                if expand:
                    self.expanded[name] = True
            self._render_groups({g["name"]: g for g in self.groups})
        self.call("delay", {"group": name}, done)

    def test_all_groups(self):
        for g in self.groups:
            self.expanded[g["name"]] = True

        def step(i):
            if i >= len(self.groups):
                self.bt_delay.set_label("测全部延迟")
                self.bt_delay.set_sensitive(True)
                return False
            self.bt_delay.set_label("测速中…(%d/%d)" % (i + 1, len(self.groups)))
            self.test_group(self.groups[i]["name"], expand=False)
            GLib.timeout_add(300, lambda: step(i + 1))
            return False
        self.bt_delay.set_sensitive(False)
        GLib.timeout_add(100, lambda: step(0))

    # ---------------------------------------------------------------- 订阅
    def _page_subs(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(6)
        page.set_margin_bottom(16)
        page.set_margin_start(16)
        page.set_margin_end(16)

        panel_eb, panel = self.panel("panel", spacing=8)
        panel.pack_start(self.label("配置文件", "h2"), False, False, 0)
        panel.pack_start(self.label("点「应用」切换，内核自动重启", "mut"), False, False, 0)
        self.prof_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        panel.pack_start(self.prof_box, False, False, 0)
        page.pack_start(panel_eb, False, False, 0)

        imp_eb, imp = self.panel("panel", spacing=8)
        imp.pack_start(self.label("新增订阅", "h2"), False, False, 0)
        imp.pack_start(self.label("粘贴 Clash / Mihomo 订阅链接；名称可留空，会按域名自动起名。", "mut"),
                       False, False, 0)
        row = Gtk.Box(spacing=6)
        self.en_name = Gtk.Entry()
        self.en_name.set_placeholder_text("名称（可选）")
        self.en_name.set_width_chars(16)
        self.en_url = Gtk.Entry()
        self.en_url.set_placeholder_text("https://example.com/subscribe?token=...")
        self.en_url.set_hexpand(True)
        self.en_url.connect("activate", lambda _e: self.do_import())
        row.pack_start(self.en_name, False, False, 0)
        row.pack_start(self.en_url, True, True, 0)
        row.pack_start(self.btn("粘贴", self.paste_url), False, False, 0)
        self.bt_import = self.btn("导入", self.do_import, "primary")
        row.pack_start(self.bt_import, False, False, 0)
        imp.pack_start(row, False, False, 0)
        self.lb_import = self.label("", "mut")
        imp.pack_start(self.lb_import, False, False, 0)
        page.pack_start(imp_eb, False, False, 0)
        page.pack_start(Gtk.Box(), True, True, 0)
        return page

    def refresh_profiles(self):
        def done(res):
            if res.get("ok"):
                self.profiles = res.get("profiles") or []
                self._render_profiles()
        self.call("profiles", {}, done)

    def _render_profiles(self):
        for ch in list(self.prof_box.get_children()):
            self.prof_box.remove(ch)
        if not self.profiles:
            self.prof_box.pack_start(self.label("还没有配置文件，先导入一个订阅", "mut"),
                                     False, False, 0)
            self.prof_box.show_all()
            return
        for p in self.profiles:
            row_eb, row = self.panel("card", spacing=6, pad=12)
            top = Gtk.Box(spacing=8)
            name_box = Gtk.Box(spacing=6)
            name_box.pack_start(self.label(p["name"], "grpname"), False, False, 0)
            top.pack_start(name_box, False, False, 0)
            if p.get("active"):
                top.pack_start(self.label("当前", "chip ok"), False, False, 0)
            top.pack_start(Gtk.Box(), True, True, 0)
            if not p.get("active"):
                top.pack_start(self.btn("应用", lambda n=p["name"]: self.apply_profile(n),
                                        "primary"), False, False, 0)
            top.pack_start(self.btn("重命名",
                                    lambda n=p["name"], bx=name_box: self.rename_inline(n, bx)),
                           False, False, 0)
            top.pack_start(self.btn("用量", lambda n=p["name"]: self.usage_profile(n)),
                           False, False, 0)
            top.pack_start(self.btn("更新", lambda n=p["name"]: self.update_profile(n)),
                           False, False, 0)
            top.pack_start(self.btn("删除", lambda n=p["name"]: self.remove_profile(n)),
                           False, False, 0)
            row.pack_start(top, False, False, 0)
            info = p.get("info") or {}
            if info.get("total"):
                used = (info.get("upload") or 0) + (info.get("download") or 0)
                txt = fmt_bytes(used) + " / " + fmt_bytes(info["total"]) + " · 剩 " + \
                    fmt_bytes(max(0, info["total"] - used))
                if info.get("expire"):
                    try:
                        txt += " · 到期 " + datetime.datetime.fromtimestamp(
                            int(info["expire"])).strftime("%Y/%m/%d")
                    except Exception:
                        pass
                row.pack_start(self.label(txt, "mut"), False, False, 0)
                pb = Gtk.ProgressBar()
                pb.set_fraction(min(1.0, max(0.0, used / float(info["total"] or 1))))
                pb.set_size_request(280, -1)
                row.pack_start(pb, False, False, 0)
            else:
                row.pack_start(self.label("用量未知（点「用量」查询）", "mut"), False, False, 0)
            self.prof_box.pack_start(row_eb, False, False, 0)
        self.prof_box.show_all()

    def _after_profiles(self, res, ok_msg):
        msg = ok_msg if res.get("ok") else ("失败：" + str(res.get("msg") or ""))
        self.lb_import.set_text(msg)
        self.refresh_profiles()
        self.refresh_state()

    def apply_profile(self, name):
        self._set_status("busy", "切换配置中…")
        self.lb_import.set_text("正在切换 " + name + " …（内核重启）")

        def done(res):
            self._after_profiles(res, "已切换到 " + name)
        self.call("profile-apply", {"name": name}, done)

    def usage_profile(self, name):
        self.call("profile-usage", {"name": name}, lambda r: self._after_profiles(r, "用量已更新"))

    def update_profile(self, name):
        self.call("profile-update", {"name": name}, lambda r: self._after_profiles(r, "已更新 " + name))

    def remove_profile(self, name):
        active = any(p["name"] == name and p.get("active") for p in self.profiles)

        def done(res):
            self._after_profiles(res, "已删除")
        self.call("profile-remove", {"name": name}, done)
        if active:
            self.call("restart", {}, lambda r: None)

    def rename_inline(self, name, name_box):
        """在行内直接改名，避免弹窗导致输入法不跟随。"""
        for ch in list(name_box.get_children()):
            name_box.remove(ch)
        entry = Gtk.Entry()
        entry.set_text(name)
        entry.set_width_chars(18)
        entry.show()

        def commit():
            new = entry.get_text().strip()
            if not new or new == name:
                self.refresh_profiles()
                return

            def done(res):
                self._after_profiles(res, "已重命名为 " + new)
            self.call("profile-rename", {"from": name, "to": new}, done)

        ok = self.btn("确定", commit, "primary")
        cancel = self.btn("取消", lambda: self.refresh_profiles())
        for w in (ok, cancel):
            w.show()
        name_box.pack_start(entry, False, False, 0)
        name_box.pack_start(ok, False, False, 0)
        name_box.pack_start(cancel, False, False, 0)
        entry.connect("activate", lambda _e: commit())
        GLib.idle_add(lambda: (entry.grab_focus(), False)[1])

    def paste_url(self):
        def done(res):
            if res.get("ok") and res.get("text"):
                self.en_url.set_text(res["text"].strip())
                if not self.en_name.get_text().strip():
                    try:
                        from urllib.parse import urlparse
                        host = urlparse(res["text"].strip()).netloc
                        self.en_name.set_text(host.replace("www.", ""))
                    except Exception:
                        pass
            else:
                self.lb_import.set_text(res.get("msg") or "剪贴板读取失败")
        self.call("clipboard", {}, done)

    def do_import(self):
        url = self.en_url.get_text().strip()
        if not url:
            return
        self.lb_import.set_text("正在下载…")
        self.bt_import.set_sensitive(False)

        def done(res):
            self.bt_import.set_sensitive(True)
            ok = bool(res.get("ok"))
            if ok:
                self.en_url.set_text("")
                self.en_name.set_text("")
                self.lb_import.set_text("已导入「" + str(res.get("name") or "") + "」并切换")
            else:
                self.lb_import.set_text("导入失败：" + str(res.get("msg") or "")[:160])
            self.refresh_profiles()
            self.refresh_state()
        self.call("profile-add", {"url": url, "name": self.en_name.get_text().strip()}, done)

    # ---------------------------------------------------------------- 设置
    def _page_settings(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(6)
        page.set_margin_bottom(16)
        page.set_margin_start(16)
        page.set_margin_end(16)

        port_eb, port_panel = self.panel("panel", spacing=8)
        port_panel.pack_start(self.label("代理端口", "h2"), False, False, 0)
        port_panel.pack_start(self.label("混合代理端口（HTTP + SOCKS5），修改后写入配置并重启内核。", "mut"),
                              False, False, 0)
        prow = Gtk.Box(spacing=6)
        self.en_port = Gtk.Entry()
        self.en_port.set_width_chars(8)
        self.en_port.connect("activate", lambda _e: self.save_port())
        prow.pack_start(self.en_port, False, False, 0)
        prow.pack_start(self.btn("保存", self.save_port, "primary"), False, False, 0)
        self.lb_port = self.label("", "mut")
        prow.pack_start(self.lb_port, False, False, 0)
        port_panel.pack_start(prow, False, False, 0)
        page.pack_start(port_eb, False, False, 0)

        sys_eb, sys_panel = self.panel("panel", spacing=6)
        sys_panel.pack_start(self.label("系统", "h2"), False, False, 0)
        self.sw_lan = self._switch_row("允许局域网设备使用本机代理", sys_panel, self.toggle_lan)
        lanrow = Gtk.Box(spacing=6)
        lanrow.set_margin_start(2)
        lanrow.pack_start(self.label("局域网端口", "mut"), False, False, 0)
        self.en_lanport = Gtk.Entry()
        self.en_lanport.set_width_chars(8)
        self.en_lanport.connect("activate", lambda _e: self.save_lan_port())
        lanrow.pack_start(self.en_lanport, False, False, 0)
        lanrow.pack_start(self.btn("保存", self.save_lan_port), False, False, 0)
        self.lb_lanaddr = self.label("", "mut")
        lanrow.pack_start(self.lb_lanaddr, False, False, 0)
        sys_panel.pack_start(lanrow, False, False, 0)
        sys_panel.pack_start(Gtk.Separator(), False, False, 0)
        self.sw_sys2 = self._switch_row("系统代理", sys_panel, self.toggle_sysproxy)
        sys_panel.pack_start(Gtk.Separator(), False, False, 0)
        self.sw_auto = self._switch_row("开机自启（登录后后台驻留托盘）", sys_panel, self.toggle_autostart)
        self.lb_lanip = self.label("本机 IP -", "mut")
        sys_panel.pack_start(self.lb_lanip, False, False, 0)
        self.lb_core = self.label("内核状态 -", "mut")
        sys_panel.pack_start(self.lb_core, False, False, 0)
        self.lb_cfg = self.label("配置文件 -", "mut")
        sys_panel.pack_start(self.lb_cfg, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.set_margin_top(4)
        row.pack_start(self.btn("重启内核", self.restart_core), False, False, 0)
        row.pack_start(self.btn("退出 Harbor", lambda: self.request_quit("panel")), False, False, 0)
        sys_panel.pack_start(row, False, False, 0)
        page.pack_start(sys_eb, False, False, 0)
        page.pack_start(Gtk.Box(), True, True, 0)
        return page

    def save_port(self):
        try:
            port = int(self.en_port.get_text().strip())
            if not (1024 < port < 65535):
                raise ValueError
        except Exception:
            self.lb_port.set_text("端口无效（1025-65534）")
            return
        self.lb_port.set_text("写入配置并重启内核…")
        self.call("set-port", {"port": port}, lambda r: self.lb_port.set_text(
            "已改为 %d" % port if r.get("ok") else ("失败：" + str(r.get("msg") or ""))))

    def toggle_sysproxy(self, state):
        want = bool(state)

        def done(res):
            if bool(res.get("sysproxy")) != want:
                self.lb_port.set_text("系统代理切换失败（gsettings 未生效）")
            self.refresh_state()
        self.call("sysproxy", {"on": want}, done)

    def toggle_tun(self, state):
        want = bool(state)
        self._set_status("busy", "TUN 处理中…")

        def done(res):
            def recheck(tries=0):
                on = bool(self.action("tun-state", {}).get("on"))
                if on == want or tries >= 8:
                    self.refresh_state()
                    return False
                GLib.timeout_add(500, lambda: recheck(tries + 1))
                return False
            GLib.timeout_add(800, recheck)
        self.call("tun", {"on": want}, done)

    def toggle_lan(self, state):
        on = bool(state)

        def done(res):
            if not res.get("ok"):
                self.lb_port.set_text("局域网代理设置失败：" + str(res.get("msg") or "")[:80])
            self.refresh_state()
        self.call("set-lan", {"on": on}, done)

    def save_lan_port(self):
        try:
            port = int(self.en_lanport.get_text().strip())
            if not (1024 < port < 65535):
                raise ValueError
        except Exception:
            self.lb_port.set_text("局域网端口无效（1025-65534）")
            return
        self.lb_port.set_text("正在应用局域网端口 %d…" % port)

        def done(res):
            if res.get("ok"):
                self.lb_port.set_text("局域网端口已改为 %d" % port)
            else:
                self.lb_port.set_text("设置失败：" + str(res.get("msg") or "")[:100])
            self.refresh_state()
        self.call("set-lan-port", {"port": port}, done)

    def toggle_autostart(self, state):
        self.call("autostart", {"on": bool(state)}, lambda r: self.refresh_state())

    def set_mode(self, mode):
        self.mode = mode
        self.call("api", {"path": "/configs", "method": "PATCH", "body": {"mode": mode}},
                  lambda r: self.refresh_state())

    def restart_core(self):
        self._set_status("busy", "内核重启中…")
        self.call("restart", {}, lambda r: self.refresh_state())

    # ---------------------------------------------------------------- state
    def refresh_state(self):
        """一次 ui-state 调用拿回全部状态（原来要 3 次 IPC/HTTP）。"""
        def done(res):
            if not res.get("ok") or not res.get("online", True):
                self._set_status("off", "内核离线")
                self.foot.set_text("内核离线")
                return
            self._set_status("ok", "内核在线")
            self.sys_on = bool(res.get("sysproxy"))
            self.auto_on = bool(res.get("autostart"))
            self.lan_on = bool(res.get("allow_lan"))
            self.tun_on = bool(res.get("tun"))
            self.sw_sys.set_active(self.sys_on)
            self.sw_sys2.set_active(self.sys_on)
            self.sw_auto.set_active(self.auto_on)
            self.sw_lan.set_active(self.lan_on)
            self.sw_tun.set_active(self.tun_on)
            mode = res.get("mode") or "rule"
            self.mode = mode
            for k, b in self.mode_btns.items():
                b.set_active(k == mode)
            if not self.en_port.has_focus():
                self.en_port.set_text(str(res.get("port") or 7890))
            lan_port = res.get("lan_port")
            self.lan_on = bool(res.get("allow_lan"))
            if lan_port and not self.en_lanport.has_focus():
                self.en_lanport.set_text(str(lan_port))
            ip = res.get("lan") or "-"
            self.lb_lanip.set_text("本机 IP " + ip)
            if self.lan_on and lan_port:
                self.lb_lanaddr.set_text("其他设备用 %s : %s" % (ip, lan_port))
            else:
                self.lb_lanaddr.set_text("（局域网代理未开启）")
            self.lb_core.set_text("内核在线 · 端口 %s" % (res.get("port") or ""))
            self.lb_cfg.set_text("配置文件 " + (res.get("config") or "-"))
            self.foot.set_text("内核在线 · 端口 %s" % (res.get("port") or ""))
        self.call("ui-state", {}, done)

    def tick_state(self):
        self.refresh_state()
        return True

    def tick_traffic(self):
        def done(res):
            if not res.get("ok"):
                self._set_status("off", "内核离线")
                return
            self._set_status("ok", "内核在线")
            up, dn = int(res.get("up") or 0), int(res.get("down") or 0)
            self.hist.append((up, dn))
            if len(self.hist) > 60:
                self.hist.pop(0)
            self.lb_up.set_text(fmt_speed(up))
            self.lb_dn.set_text(fmt_speed(dn))
            self.lb_mem.set_text(fmt_size(res.get("mem")))
            self.lb_conn.set_text(str(res.get("conns") or 0))
            self.lb_leg_dn.set_text("下载 %s" % fmt_speed(dn))
            self.lb_leg_up.set_text("上传 %s" % fmt_speed(up))
            self.area.queue_draw()
        self.call("traffic", {}, done)
        return True

    def reload_all(self):
        self.refresh_state()
        self.refresh_profiles()
        self.refresh_groups()
