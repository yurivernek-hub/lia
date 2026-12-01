import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';

import { Extension } from 'resource:///org/gnome/shell/extensions/extension.js';

const BUS = 'org.jarvisb.GnomeDesktop';
const BACKGROUND_TITLE = 'LIA Desktop Background';
const POPUP_TITLE = 'LIA';
const WINDOW_COVERAGE = 0.25;
const API = `
<node>
  <interface name="${BUS}">
    <method name="Layout">
      <arg name="connector" type="s" direction="in"/>
      <arg name="monitorPresent" type="b" direction="out"/>
      <arg name="backgroundReady" type="b" direction="out"/>
      <arg name="desktopClear" type="b" direction="out"/>
    </method>
  </interface>
</node>`;

export default class LiaDesktop extends Extension {
    enable() {
        this._backgrounds = new WeakSet();
        this._popups = new WeakSet();
        this._export = Gio.DBusExportedObject.wrapJSObject(API, this);
        this._export.export(Gio.DBus.session, '/org/jarvisb/GnomeDesktop');
        this._busId = Gio.bus_own_name_on_connection(
            Gio.DBus.session, BUS, Gio.BusNameOwnerFlags.NONE, null, null);
    }

    disable() {
        this._export.unexport();
        Gio.bus_unown_name(this._busId);
        // Once the bus name is gone, the Qt client removes its desktop surface.
        this._backgrounds = null;
        this._popups = null;
        this._export = null;
    }

    LayoutAsync([connector], invocation) {
        try {
            const [pid] = invocation.get_connection().call_sync(
                'org.freedesktop.DBus', '/org/freedesktop/DBus',
                'org.freedesktop.DBus', 'GetConnectionUnixProcessID',
                new GLib.Variant('(s)', [invocation.get_sender()]),
                new GLib.VariantType('(u)'), Gio.DBusCallFlags.NONE,
                200, null).deep_unpack();
            invocation.return_value(new GLib.Variant('(bbb)', this._layout(pid, connector)));
        } catch (error) {
            invocation.return_dbus_error(`${BUS}.Unavailable`, 'Desktop layout unavailable');
            console.warn(`LIA Desktop: ${error.message}`);
        }
    }

    _layout(pid, connector) {
        const windows = global.get_window_actors().map(actor => actor.meta_window);
        const own = windows.filter(window => window.get_pid() === pid);
        const popup = own.find(window => window.get_title() === POPUP_TITLE);
        if (popup)
            this._placePopup(popup);

        const monitor = connector.toUpperCase().startsWith('HDMI')
            ? global.backend.get_monitor_manager().get_monitor_for_connector(connector)
            : -1;
        if (monitor < 0)
            return [false, false, false];

        const geometry = global.display.get_monitor_geometry(monitor);
        const background = own.find(window => window.get_title() === BACKGROUND_TITLE);
        const ready = background ? this._placeBackground(background, monitor, geometry) : false;
        const workspace = global.workspace_manager.get_active_workspace();
        const area = geometry.width * geometry.height;
        const busy = windows.some(window => {
            if (window.get_pid() === pid || window.minimized ||
                !window.located_on_workspace(workspace) || !window.showing_on_its_workspace() ||
                window.is_skip_taskbar() || window.get_window_type() !== Meta.WindowType.NORMAL)
                return false;
            const r = window.get_frame_rect();
            const w = Math.max(0, Math.min(r.x + r.width, geometry.x + geometry.width) -
                Math.max(r.x, geometry.x));
            const h = Math.max(0, Math.min(r.y + r.height, geometry.y + geometry.height) -
                Math.max(r.y, geometry.y));
            return w * h >= area * WINDOW_COVERAGE;
        });
        return [true, ready, !busy];
    }

    _placeBackground(window, monitor, geometry) {
        if (!this._backgrounds.has(window)) {
            window.set_type(Meta.WindowType.DESKTOP);
            window.hide_from_window_list();
            window.stick();
            window.lower();
            this._backgrounds.add(window);
        }
        const frame = window.get_frame_rect();
        if (frame.x === geometry.x && frame.y === geometry.y &&
            frame.width === geometry.width && frame.height === geometry.height)
            return true;
        if (window.get_monitor() !== monitor)
            window.move_to_monitor(monitor);
        window.move_resize_frame(true, geometry.x, geometry.y, geometry.width, geometry.height);
        return false;
    }

    _placePopup(window) {
        if (this._popups.has(window))
            return;
        const frame = window.get_frame_rect();
        if (frame.width <= 0 || frame.height <= 0)
            return;
        const monitor = global.display.get_current_monitor();
        const bounds = window.get_work_area_for_monitor(monitor);
        window.move_frame(true, Math.round(bounds.x + (bounds.width - frame.width) / 2),
            Math.round(bounds.y + Math.max(48, bounds.height * 0.06)));
        this._popups.add(window);
    }
}
