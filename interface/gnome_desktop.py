"""GNOME-specific placement for the existing QML desktop and pop-up."""

import json
from pathlib import Path

from PySide6.QtCore import QMetaObject, QObject, Property, QTimer, Qt, QUrl, Signal, Slot
from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher
from PySide6.QtGui import QColor, QRegion
from PySide6.QtQml import QQmlComponent, QQmlContext
from PySide6.QtQuick import QQuickWindow

BUS = "org.jarvisb.GnomeDesktop"


class GnomeDesktop(QObject):
    busyChanged = Signal()
    event = Signal(str)

    def __init__(self, app, engine, bridge, *, background, image=""):
        super().__init__(app)
        self.app = app
        self.bridge = bridge
        self._background_enabled = background
        self._window = None
        self._name = ""
        self._ready = False
        self._background_color = None
        self._busy = []
        self._pending = None
        self._unavailable = False
        self._bus = QDBusConnection.sessionBus()

        self._context = QQmlContext(engine.rootContext(), self)
        self._context.setContextProperty("bridge", self)
        self._context.setContextProperty("imageBackground", QUrl.fromLocalFile(image) if image else QUrl())
        path = Path(__file__).resolve().parent.parent / "background" / "background.qml"
        self._component = QQmlComponent(engine, QUrl.fromLocalFile(str(path)), self)
        bridge.event.connect(self.event)

        self._timer = QTimer(self)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self._poll)
        self._timer.start()
        self._poll()

    @Property(list, notify=busyChanged)
    def busy(self):
        return self._busy

    @Slot(str)
    def send(self, action):
        self.bridge.send(action)

    def _screen(self):
        if self._background_enabled:
            return next((screen for screen in self.app.screens()
                         if screen.name().upper().startswith("HDMI")), None)
        return None

    def _poll(self):
        if self._pending is not None:
            return
        screen = self._screen()
        connector = screen.name() if screen is not None else ""
        request = QDBusMessage.createMethodCall(BUS, "/org/jarvisb/GnomeDesktop", BUS, "Layout")
        request.setArguments([connector])
        watcher = QDBusPendingCallWatcher(self._bus.asyncCall(request, 600), self)
        self._pending = watcher
        watcher.finished.connect(lambda: self._reply(watcher, connector))

    def _reply(self, watcher, connector):
        reply = watcher.reply()
        watcher.deleteLater()
        self._pending = None
        screen = self._screen()
        if connector != (screen.name() if screen is not None else ""):
            self._apply(None, False, False)
            return
        available = reply.type() == QDBusMessage.MessageType.ReplyMessage
        if not available and not self._unavailable:
            print("[interface] GNOME extension unavailable; using the pop-up.", flush=True)
        self._unavailable = not available
        present, ready, free = reply.arguments() if available else (False, False, False)
        self._apply(screen if present else None, ready, free)

    def _apply(self, screen, ready, free):
        name = screen.name() if screen is not None else ""
        if self._window is not None and (self._name != name or not self._window.isVisible()):
            self._window.hide()
            self._window.deleteLater()
            self._window = None
            self._ready = False
        if screen is not None and self._window is None:
            self._open(screen)
            ready = False
        visible_background = self._window is not None and ready
        if self._window is not None and visible_background != self._ready:
            self._window.contentItem().setOpacity(1 if visible_background else 0)
            self._window.setColor(self._background_color if visible_background else QColor(0, 0, 0, 0))
            self._window.setMask(QRegion() if visible_background else QRegion(-1, -1, 1, 1))
            self._ready = visible_background
        busy = [name] if self._window is not None and (not ready or not free) else []
        if busy != self._busy:
            self._busy = busy
            self.busyChanged.emit()
        had_popup = self.bridge.popupAllowed
        self.bridge.setFree([name] if visible_background and free else [])
        panel = self.bridge.window
        if not had_popup and self.bridge.popupAllowed and panel.property("state") != "sleeping":
            QMetaObject.invokeMethod(panel, "show")

    def _open(self, screen):
        window = self._component.createWithInitialProperties({"output": screen.name()}, self._context)
        if window is None:
            if self._component.isError():
                print("[interface] Could not load GNOME desktop:", self._component.errorString(), flush=True)
                self._background_enabled = False
            return
        if not isinstance(window, QQuickWindow):
            window.deleteLater()
            self._background_enabled = False
            return
        self._window = window
        self._name = screen.name()
        window.setTitle("LIA Desktop Background")
        window.setFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        window.setScreen(screen)
        # A monitor-sized normal Wayland window is auto-maximized by Mutter
        # before the extension can give it desktop placement.
        window.resize(320, 240)
        # Keep the surface transparent until Mutter has promoted and placed it.
        self._background_color = window.color()
        window.setColor(QColor(0, 0, 0, 0))
        window.contentItem().setOpacity(0)
        # A non-empty mask outside the surface creates an empty input region.
        window.setMask(QRegion(-1, -1, 1, 1))
        window.show()
        self.event.emit(json.dumps({
            "event": "state",
            "state": self.bridge.window.property("state"),
            "accent_color": self.bridge.window.property("accentName"),
        }))
