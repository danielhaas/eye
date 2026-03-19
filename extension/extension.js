import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const IFACE_XML = `
<node>
  <interface name="com.eye.WindowService">
    <method name="GetWindows">
      <arg type="s" direction="out" name="windows"/>
    </method>
    <method name="ActivateWindow">
      <arg type="u" direction="in" name="windowId"/>
      <arg type="b" direction="out" name="success"/>
    </method>
    <method name="GetScreenSize">
      <arg type="s" direction="out" name="size"/>
    </method>
  </interface>
</node>`;

export default class EyeGazeExtension extends Extension {
    _dbusImpl = null;
    _ownerId = 0;

    enable() {
        this._service = {
            GetWindows: () => {
                const windows = [];
                for (const actor of global.get_window_actors()) {
                    const win = actor.get_meta_window();
                    if (win.get_window_type() !== Meta.WindowType.NORMAL)
                        continue;
                    if (win.is_skip_taskbar())
                        continue;
                    const rect = win.get_frame_rect();
                    windows.push({
                        id: win.get_stable_sequence(),
                        title: win.get_title() || '',
                        x: rect.x,
                        y: rect.y,
                        width: rect.width,
                        height: rect.height,
                        focused: win.has_focus(),
                        wm_class: win.get_wm_class() || '',
                    });
                }
                return JSON.stringify(windows);
            },

            ActivateWindow: (id) => {
                for (const actor of global.get_window_actors()) {
                    const win = actor.get_meta_window();
                    if (win.get_stable_sequence() === id) {
                        win.activate(global.get_current_time());
                        return true;
                    }
                }
                return false;
            },

            GetScreenSize: () => {
                const display = global.display;
                const nMonitors = display.get_n_monitors();
                const monitors = [];
                for (let i = 0; i < nMonitors; i++) {
                    const rect = display.get_monitor_geometry(i);
                    monitors.push({
                        index: i,
                        x: rect.x,
                        y: rect.y,
                        width: rect.width,
                        height: rect.height,
                        primary: i === display.get_primary_monitor(),
                    });
                }
                return JSON.stringify(monitors);
            },
        };

        const ifaceInfo = Gio.DBusNodeInfo.new_for_xml(IFACE_XML)
            .interfaces[0];
        this._dbusImpl = Gio.DBusExportedObject.wrapJSObject(
            ifaceInfo, this._service);
        this._dbusImpl.export(Gio.DBus.session, '/com/eye/WindowService');

        this._ownerId = Gio.bus_own_name(
            Gio.BusType.SESSION,
            'com.eye.WindowService',
            Gio.BusNameOwnerFlags.NONE,
            null, null, null);

        console.log('EyeGaze: D-Bus service started');
    }

    disable() {
        if (this._dbusImpl) {
            this._dbusImpl.unexport();
            this._dbusImpl = null;
        }
        if (this._ownerId) {
            Gio.bus_unown_name(this._ownerId);
            this._ownerId = 0;
        }
        console.log('EyeGaze: D-Bus service stopped');
    }
}
