#!/usr/bin/env python3
"""极简 StatusNotifierItem（SNI）+ DBusMenu 托盘实现。

XFCE 4.20 面板的系统托盘只支持 SNI（不支持旧的 XEmbed），而 FreeBSD 的
libappindicator 太老、不会注册 SNI，所以这里直接按规范实现最小可用版本。
"""
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gio, GLib, Gtk, Gdk  # noqa: E402

SNI_XML = """<node>
  <interface name="org.kde.StatusNotifierItem">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <method name="Activate">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="SecondaryActivate">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="ContextMenu">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="Scroll">
      <arg type="i" name="delta" direction="in"/>
      <arg type="s" name="orientation" direction="in"/>
    </method>
  </interface>
</node>"""

MENU_XML = """<node>
  <interface name="com.canonical.dbusmenu">
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <method name="GetLayout">
      <arg type="i" name="parentId" direction="in"/>
      <arg type="i" name="recursionDepth" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="u" name="revision" direction="out"/>
      <arg type="(ia{sv}av)" name="layout" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="a(ia{sv})" name="properties" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="name" direction="in"/>
      <arg type="v" name="value" direction="out"/>
    </method>
    <method name="Event">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="eventId" direction="in"/>
      <arg type="v" name="data" direction="in"/>
      <arg type="u" name="timestamp" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg type="a(isvu)" name="events" direction="in"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <method name="AboutToShow">
      <arg type="i" name="id" direction="in"/>
      <arg type="b" name="needUpdate" direction="out"/>
    </method>
    <signal name="LayoutUpdated">
      <arg type="u" name="revision"/>
      <arg type="i" name="parentId"/>
    </signal>
    <signal name="ItemsPropertiesUpdated">
      <arg type="a(ia{sv})" name="updatedProps"/>
      <arg type="a(ias)" name="removedProps"/>
    </signal>
  </interface>
</node>"""


def _root_props():
    return {"children-display": GLib.Variant("s", "submenu")}


def _safe_call(f):
    try:
        f()
    except Exception as e:
        print("[tray] 菜单动作失败: %s" % e, flush=True)


class Tray:
    """items: [{"id":1,"label":"打开","callback":fn},
              {"id":2,"type":"separator"},
              {"id":3,"label":"系统代理","type":"check","state":bool,"callback":fn},
              {"id":4,"label":"规则","type":"radio","state":bool,"callback":fn}]"""

    def __init__(self, items, title="Harbor", icon="preferences-system-network-proxy",
                 on_activate=None, on_about_to_show=None):
        self.items = items
        self.title = title
        self.icon = icon
        self.on_activate = on_activate
        self.on_about_to_show = on_about_to_show
        self.revision = 1
        # 用独立连接而不是共享 session 连接：退出时能确定性地关闭，
        # 让 StatusNotifierWatcher 马上发 Unregistered，避免托盘残留一个"幽灵"图标。
        addr = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
        self.bus = Gio.DBusConnection.new_for_address_sync(
            addr,
            Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
            | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None, None)
        self.busname = "org.kde.StatusNotifierItem-%d-1" % __import__("os").getpid()

        self._sni_info = Gio.DBusNodeInfo.new_for_xml(SNI_XML)
        self._menu_info = Gio.DBusNodeInfo.new_for_xml(MENU_XML)

        Gio.bus_own_name_on_connection(self.bus, self.busname,
                                       Gio.BusNameOwnerFlags.NONE, None, None)
        self._reg_ids = []
        self._reg_ids.append(self.bus.register_object("/StatusNotifierItem",
                                 self._sni_info.interfaces[0],
                                 self._on_sni_call, self._get_prop, None))
        self._reg_ids.append(self.bus.register_object("/MenuBar",
                                 self._menu_info.interfaces[0],
                                 self._on_menu_call, self._get_menu_prop, None))
        GLib.idle_add(self._register)

    # ---------------------------------------------------------------- SNI
    def _register(self):
        try:
            self.bus.call_sync(
                "org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
                "org.kde.StatusNotifierWatcher", "RegisterStatusNotifierItem",
                GLib.Variant("(s)", (self.busname,)), None,
                Gio.DBusCallFlags.NONE, 3000, None)
        except Exception as e:
            print("[tray] SNI 注册失败: %s" % e, flush=True)
        return False

    def _get_prop(self, conn, sender, path, iface, prop):
        vals = {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", "harbor"),
            "Title": GLib.Variant("s", self.title),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", self.icon),
            "IconThemePath": GLib.Variant("s", ""),
            "Menu": GLib.Variant("o", "/MenuBar"),
            "ItemIsMenu": GLib.Variant("b", False),
        }
        return vals.get(prop)

    def _on_sni_call(self, conn, sender, path, iface, method, params, invocation):
        if method in ("Activate", "SecondaryActivate") and self.on_activate:
            try:
                self.on_activate()
            except Exception:
                pass
        elif method == "ContextMenu":
            GLib.idle_add(self._popup_gtk_menu)
        invocation.return_value(None)

    # ---------------------------------------------------------------- menu
    def _menu_props(self):
        return {
            "label": GLib.Variant("s", ""),
            "enabled": GLib.Variant("b", True),
            "visible": GLib.Variant("b", True),
            "type": GLib.Variant("s", "separator"),
        }

    def _props_by_id(self):
        out = {0: _root_props()}
        for it in self.items:
            out[it["id"]] = self._menu_props() if it.get("type") == "separator" else self._item_props(it)
        return out

    def _item_props(self, it):
        # 注意：DBusMenu 规范里 type 只有 "standard" 和 "separator" 两种，
        # check/radio 必须用 toggle-type + toggle-state 表达；写成 type=check
        # 会被 libdbusmenu 当成未知类型直接丢弃（菜单里就少条目）。
        t = it.get("type", "standard")
        props = {
            "label": GLib.Variant("s", it.get("label", "")),
            "enabled": GLib.Variant("b", it.get("enabled", True)),
            "visible": GLib.Variant("b", it.get("visible", True)),
            "type": GLib.Variant("s", "standard"),
        }
        if t == "check":
            props["toggle-type"] = GLib.Variant("s", "checkmark")
            props["toggle-state"] = GLib.Variant("i", 1 if it.get("state") else 0)
        if t == "radio":
            props["toggle-type"] = GLib.Variant("s", "radio")
            props["toggle-state"] = GLib.Variant("i", 1 if it.get("state") else 0)
        return props

    @staticmethod
    def _v_props(props):
        b = GLib.VariantBuilder.new(GLib.VariantType("a{sv}"))
        for k, v in props.items():
            b.add_value(GLib.Variant("{sv}", (k, v)))
        return b.end()

    def _v_item(self, it):
        props = self._menu_props() if it.get("type") == "separator" else self._item_props(it)
        b = GLib.VariantBuilder.new(GLib.VariantType("(ia{sv}av)"))
        b.add_value(GLib.Variant("i", it["id"]))
        b.add_value(self._v_props(props))
        b.add_value(GLib.Variant("av", []))
        return b.end()

    def _v_layout(self, parent):
        b = GLib.VariantBuilder.new(GLib.VariantType("(ia{sv}av)"))
        b.add_value(GLib.Variant("i", parent))
        b.add_value(self._v_props(_root_props()))
        b.add_value(GLib.Variant("av", [self._v_item(it) for it in self.items]))
        return b.end()

    def _get_menu_prop(self, conn, sender, path, iface, prop):
        if prop == "Version":
            return GLib.Variant("u", 3)
        if prop == "TextDirection":
            return GLib.Variant("s", "ltr")
        if prop == "Status":
            return GLib.Variant("s", "normal")
        if prop == "IconThemePath":
            return GLib.Variant("as", [])
        return None

    def _on_menu_call(self, conn, sender, path, iface, method, params, invocation):
        if method == "GetLayout":
            parent, _depth, _names = params.unpack()
            b = GLib.VariantBuilder.new(GLib.VariantType("(u(ia{sv}av))"))
            b.add_value(GLib.Variant("u", self.revision))
            b.add_value(self._v_layout(parent))
            invocation.return_value(b.end())
            return
        if method == "GetGroupProperties":
            ids, _names = params.unpack()
            props = self._props_by_id()
            if not ids:
                ids = list(props.keys())
            result = [(i, props[i]) for i in ids if i in props]
            invocation.return_value(GLib.Variant("(a(ia{sv}))", (result,)))
            return
        if method == "GetProperty":
            iid, name = params.unpack()
            props = self._props_by_id().get(iid, {})
            invocation.return_value(GLib.Variant("(v)", (props.get(name, GLib.Variant("s", "")),)))
            return
        if method == "Event":
            iid, event_id, _data, _ts = params.unpack()
            print("[tray] Event id=%s event=%s" % (iid, event_id), file=__import__("sys").stderr, flush=True)
            if event_id == "clicked":
                for it in self.items:
                    if it["id"] == iid and it.get("callback"):
                        try:
                            it["callback"]()
                        except Exception as e:
                            print("[tray] 菜单动作失败: %s" % e, flush=True)
                        break
            invocation.return_value(None)
            return
        if method == "EventGroup":
            events, = params.unpack()
            errors = []
            for entry in events:
                try:
                    iid, event_id = entry[0], entry[1]
                except Exception:
                    continue
                print("[tray] EventGroup id=%s event=%s" % (iid, event_id),
                      file=__import__("sys").stderr, flush=True)
                if event_id == "clicked":
                    hit = False
                    for it in self.items:
                        if it.get("id") == iid and it.get("callback"):
                            hit = True
                            try:
                                it["callback"]()
                            except Exception as e:
                                print("[tray] 菜单动作失败: %s" % e, flush=True)
                                errors.append(iid)
                            break
                    if not hit:
                        errors.append(iid)
            invocation.return_value(GLib.Variant("(ai)", (errors,)))
            return
        if method == "AboutToShow":
            iid, = params.unpack()
            updated = False
            if iid == 0 and self.on_about_to_show:
                try:
                    updated = bool(self.on_about_to_show())
                    if updated:
                        self.bump()
                except Exception:
                    updated = False
            invocation.return_value(GLib.Variant("(b)", (updated,)))
            return
        invocation.return_value(None)

    # ---------------------------------------------------------------- menu popup
    def _popup_gtk_menu(self):
        try:
            if self.on_about_to_show:
                try:
                    self.on_about_to_show()
                except Exception:
                    pass
            menu = Gtk.Menu()
            _radio_group = [None]
            for it in self.items:
                t = it.get("type", "standard")
                if t == "separator":
                    menu.append(Gtk.SeparatorMenuItem())
                    continue
                if t == "check":
                    mi = Gtk.CheckMenuItem.new_with_label(it.get("label", ""))
                    mi.set_active(bool(it.get("state")))
                elif t == "radio":
                    if _radio_group[0] is None:
                        mi = Gtk.RadioMenuItem.new_with_label(None, it.get("label", ""))
                        _radio_group[0] = mi
                    else:
                        mi = Gtk.RadioMenuItem.new_with_label_from_widget(_radio_group[0], it.get("label", ""))
                    mi.set_active(bool(it.get("state")))
                else:
                    mi = Gtk.MenuItem.new_with_label(it.get("label", ""))
                cb = it.get("callback")
                if cb:
                    mi.connect("activate", lambda _w, f=cb: _safe_call(f))
                menu.append(mi)
            menu.show_all()
            menu.popup_at_pointer(None)
            return False
        except Exception as e:
            print("[tray] 弹出菜单失败: %s" % e, flush=True)
            return False

    # ---------------------------------------------------------------- shutdown
    def shutdown(self):
        """退出前调用：先把图标置为 Passive 并注销/关闭连接，让面板立刻移除托盘图标。"""
        try:
            self.bus.emit_signal(None, "/StatusNotifierItem",
                                 "org.kde.StatusNotifierItem", "NewStatus",
                                 GLib.Variant("(s)", ("Passive",)))
        except Exception:
            pass
        for rid in getattr(self, "_reg_ids", []):
            try:
                self.bus.unregister_object(rid)
            except Exception:
                pass
        try:
            self.bus.flush_sync(None)
        except Exception:
            pass
        try:
            self.bus.close_sync(None)
        except Exception:
            pass

    # ---------------------------------------------------------------- state
    def bump(self):
        """菜单状态变化后调用，让面板重新拉取布局。"""
        self.revision += 1
        try:
            self.bus.emit_signal(None, "/MenuBar", "com.canonical.dbusmenu", "LayoutUpdated",
                                 GLib.Variant("(ui)", (self.revision, 0)))
            self.bus.emit_signal(None, "/StatusNotifierItem", "org.kde.StatusNotifierItem",
                                 "NewIcon", None)
        except Exception:
            pass

    def set_title(self, title):
        self.title = title
        try:
            self.bus.emit_signal(None, "/StatusNotifierItem", "org.kde.StatusNotifierItem",
                                 "NewTitle", None)
        except Exception:
            pass
