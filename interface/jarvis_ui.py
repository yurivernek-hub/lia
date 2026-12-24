"""Jarvis B interface. This separate process listens to the Jarvis socket and draws the UI.
Jarvis keeps running if the window freezes or closes.

Environment mode (environment.qml) displays a transparent window above the wallpaper on
monitors with no apps covering the desktop. Its static gray idle scene wakes when Jarvis
is called. Popup mode (panel.qml) appears when all monitors are occupied or an interaction
such as confirmation needs a click. The KWin script (kwin_center.js) reports free monitors
via org.jarvisb.ui on D-Bus.

jarvisb.py launches this automatically. Manual options:
    python jarvis_ui.py                         # native Wayland by default
    python jarvis_ui.py --xcb                   # force XWayland/X11
    python jarvis_ui.py --environment-always    # treat all monitors as clear for testing or outside KDE
    python jarvis_ui.py --external-environment  # use the C++ background instead of creating another environment
"""

import json
import os
import signal
import sys

if "--xcb" in sys.argv:
    os.environ["QT_QPA_PLATFORM"] = "xcb"

from PySide6.QtCore import (
    ClassInfo,
    Property,
    QObject,
    QTimer,
    QProcess,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtDBus import QDBusConnection
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine

from kde import load_script,ensure_rule,log_script

# Opened by jarvisb.py (--child): if Jarvis disappears, it closes itself
# after this period without a connection (prevents a duplicate "orphaned" interface).
SECONDS_WITHOUT_JARVIS = 20

FOLDER = os.path.dirname(os.path.abspath(__file__))


def finish_other_instances():
    """Allow a single interface instance by closing any already running."""

    own_pid = os.getpid()

    for name in os.listdir("/proc"):

        if not name.isdigit() or int(name) == own_pid:
            continue

        try:

            with open(f"/proc/{name}/cmdline","rb") as f:
                command = f.read().replace(b"\0",b" ").decode(
                    "utf-8","ignore"
                )

        except OSError:
            continue

        if "jarvis_ui.py" in command and "python" in command:

            try:
                os.kill(int(name),signal.SIGTERM)
            except OSError:
                pass


def socket_path():

    base = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"

    return os.path.join(base,"jarvis.sock")


@ClassInfo(**{"D-Bus Interface": "org.jarvisb.Ui"})
class DBusService(QObject):
    """Receive the free and occupied monitor context from the KWin script."""

    context_received = Signal(str)

    @Slot(str)
    def context(self,text):
        self.context_received.emit(text)


class Bridge(QObject):
    """Connect the Jarvis socket and KWin D-Bus to QML."""

    event = Signal(str)
    outputsFreeChanged = Signal()
    popupAllowedChanged = Signal()

    def __init__(self,child=False,environment_clickable=False):

        super().__init__()

        self._child = child
        self._environment_clickable = environment_clickable  # the C++ background receives clicks
        self.window = None  # panel window (for dragging)
        self._without_connection = 0
        self._remaining_logs = 2
        self._buffer = b""

        self._free = []          # monitors with a clear desktop
        self._force_popup = False  # e.g. confirmation requires a click

        self._socket = QLocalSocket(self)
        self._socket.readyRead.connect(self._read)
        self._socket.disconnected.connect(self._disconnected)

        # Try to (re)connect every second while disconnected.
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._try)
        self._timer.start()

        self._try()

    # --- properties read by QML ---

    def _get_free(self):
        return list(self._free)

    outputsFree = Property(list,_get_free,notify=outputsFreeChanged)

    def _get_popup(self):
        return True  # The island stays visible on both clear and occupied desktops.

    popupAllowed = Property(bool,_get_popup,notify=popupAllowedChanged)

    # --- context (clear monitors) ---

    def setFree(self,names):

        if self._environment_clickable:
            # The native background uses HDMI when present and the primary
            # screen otherwise. Match that choice so an integrated display
            # can suppress the popup when the background is available there.
            screens = QGuiApplication.screens()
            target = next((screen.name() for screen in screens
                           if screen.name().upper().startswith("HDMI")), None)
            if target is None:
                primary = QGuiApplication.primaryScreen()
                target = primary.name() if primary is not None else None
            names = [name for name in names if name == target]
        else:
            # The windowed fallback environment is restricted to HDMI.
            names = [name for name in names if name.upper().startswith("HDMI")]

        names = sorted(names)

        if names == self._free:
            return

        self._free = names

        self.outputsFreeChanged.emit()
        self.popupAllowedChanged.emit()

        print(
            f"[interface] monitores livres: "
            f"{', '.join(names) if names else '(nenhum) -> pop-up'}",
            flush=True
        )

    @Slot(str)
    def processContext(self,text):

        try:
            data = json.loads(text)
        except ValueError:
            return

        for s in data.get("outputs",[]):

            if not s.get("free") and s.get("name"):

                print(
                    f"[interface] {s['name']}: ocupado por "
                    f"{s.get('por') or '?'}",
                    flush=True
                )

        self.setFree([
            s["name"]
            for s in data.get("outputs",[])
            if s.get("free") and s.get("name")
        ])

    def _force(self,value):

        if self._force_popup != value:
            self._force_popup = value
            self.popupAllowedChanged.emit()

    # --- socket connection to Jarvis ---

    def _try(self):

        state = self._socket.state()

        if state == QLocalSocket.LocalSocketState.ConnectedState:
            self._without_connection = 0
            return

        if state == QLocalSocket.LocalSocketState.UnconnectedState:

            self._without_connection += 1

            if self._child and self._without_connection >= SECONDS_WITHOUT_JARVIS:

                print("[interface] Jarvis não está mais rodando; fechando.")
                QGuiApplication.quit()

                return

            self._socket.connectToServer(socket_path())

    def _print_log(self):
        """Show script diagnostics from the KWin log."""

        lines = log_script()

        if not lines:

            print(
                "[interface] nenhuma mensagem do script do KWin no "
                "journal (ele pode não ter carregado).",
                flush=True
            )

            return

        print("[interface] log do script do KWin:",flush=True)

        for line in lines:
            print(f"    {line}",flush=True)

    def _read(self):

        self._buffer += bytes(self._socket.readAll())

        while b"\n" in self._buffer:

            line,self._buffer = self._buffer.split(b"\n",1)

            if not line.strip():
                continue

            # Confirmation requires a click: the environment does not receive
            # clicks, so confirmation uses the popup. Return to normal
            # when Jarvis sleeps. (Update BEFORE forwarding the event.)
            if (
                b'"event": "confirmation"' in line
                and not self._environment_clickable
            ):
                self._force(True)

            elif (
                b'"event": "state"' in line
                and b'"sleeping"' in line
            ):
                self._force(False)

            self.event.emit(line.decode("utf-8","replace"))

            if b'"awakened"' in line and self._remaining_logs > 0:

                self._remaining_logs -= 1
                QTimer.singleShot(2500,self._print_log)

    def _disconnected(self):

        self._buffer = b""

        self.event.emit(
            json.dumps({"event": "state","state": "sleeping"})
        )

    def _send_json(self,data):

        if (
            self._socket.state()
            != QLocalSocket.LocalSocketState.ConnectedState
        ):
            return

        line = json.dumps(data) + "\n"

        self._socket.write(line.encode("utf-8"))
        self._socket.flush()

    @Slot(str)
    def send(self,action):
        self._send_json({"action": action})

    @Slot(str, str, str)
    def dashboardAction(self, kind, command, value):
        self._send_json({"action": "dashboard", "kind": kind, "command": command, "value": value})

    @Slot(str)
    def sendText(self,text):
        """Treat text typed in the panel like spoken input."""
        self._send_json({"action": "text","text": text})

    @Slot()
    def moveWindow(self):
        """Start dragging the window and let the compositor move it."""

        if self.window is not None:
            self.window.startSystemMove()


def register_dbus(bridge):
    """Expose org.jarvisb.ui on D-Bus for KWin context updates."""

    event_bus = QDBusConnection.sessionBus()

    if not event_bus.isConnected():

        print("[interface] D-Bus indisponível: só pop-up.",flush=True)

        return None

    service = DBusService()
    service.context_received.connect(bridge.processContext)

    if not event_bus.registerService("org.jarvisb.ui"):

        print(
            "[interface] não consegui registrar org.jarvisb.ui "
            "(outra interface ainda viva?).",
            flush=True
        )

        return None

    event_bus.registerObject(
        "/ui",
        service,
        QDBusConnection.RegisterOption.ExportAllSlots
    )

    return service


def main():

    finish_other_instances()

    app = QGuiApplication(sys.argv)

    # Windows disappear and reappear; the process must not exit because of that.
    app.setQuitOnLastWindowClosed(False)

    screen = app.primaryScreen().availableGeometry()

    # The launcher historically used the Portuguese spelling. Accept both so
    # the fallback QML environment does not stack over the native background.
    external = any(
        argument in ("--external-environment", "--environment-externo")
        for argument in sys.argv
    )

    gnome = "--gnome" in sys.argv
    bridge = Bridge(
        child="--child" in sys.argv,
        environment_clickable=external or (gnome and "--gnome-background" in sys.argv)
    )
    if gnome:
        bridge._remaining_logs = 0

    if "--environment-always" in sys.argv:

        # Testing / outside KDE: all monitors count as clear.
        bridge.setFree([s.name() for s in app.screens()])

    if not gnome:
        # The D-Bus service must exist BEFORE the KWin script loads
        # (it sends the context as soon as it starts).
        dbus_service = register_dbus(bridge)  # noqa: F841 (keep reference)

        try:

            rule_ok = ensure_rule()

            script_ok,detail = load_script(
                os.path.join(FOLDER,"kwin_center.js")
            )

            print(
                f"[interface] regra do KWin: "
                f"{'ok' if rule_ok else 'não aplicada'} | "
                f"script: "
                f"{'ok' if script_ok else 'NÃO carregou (' + detail + ')'}",
                flush=True
            )

        except Exception as e:
            print(f"[!] Não consegui configurar o KWin: {e}")

    engine = QQmlApplicationEngine()

    context = engine.rootContext()
    context.setContextProperty("bridge",bridge)
    context.setContextProperty("geoX",screen.x())
    context.setContextProperty("geoY",screen.y())
    context.setContextProperty("geoW",screen.width())
    context.setContextProperty("geoH",screen.height())

    # On Plasma Wayland, a layer-shell surface can be anchored to the physical
    # top edge. Ordinary Wayland windows cannot choose their own position.
    island_binary = os.path.join(FOLDER, "island", "build", "lia-island")
    kde_wayland = (
        "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
        and os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
        and not gnome
    )
    if kde_wayland and os.access(island_binary, os.X_OK):
        island = QProcess(app)
        island.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedChannels)
        island.start(island_binary, [os.path.join(FOLDER, "panel.qml")])
        if island.waitForStarted(3000):
            print("[interface] Ilha ancorada ao topo via layer-shell.", flush=True)
            island.finished.connect(lambda *_: app.quit())
            app.aboutToQuit.connect(lambda: island.kill() if island.state() != QProcess.ProcessState.NotRunning else None)
            sys.exit(app.exec())
        print("[interface] Não foi possível iniciar layer-shell; usando janela Qt.", flush=True)

    engine.load(QUrl.fromLocalFile(os.path.join(FOLDER,"panel.qml")))

    if not engine.rootObjects():
        sys.exit(1)

    bridge.window = engine.rootObjects()[0]

    # Windowed environment mode (fallback): only when there is NO C++ background.
    if gnome:
        from gnome_desktop import GnomeDesktop

        image = sys.argv[sys.argv.index("--gnome-image") + 1] if "--gnome-image" in sys.argv else ""
        desktop = GnomeDesktop(app, engine, bridge, background="--gnome-background" in sys.argv, image=image)
    elif not external:
        engine.load(QUrl.fromLocalFile(os.path.join(FOLDER,"environment.qml")))

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
