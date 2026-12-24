"""Jarvis B event bus.

Jarvis serves a local Unix socket at $XDG_RUNTIME_DIR/jarvis.sock and sends one JSON line
per event. The interface listens as a client and may reply with {"action": "confirm"} or
{"action": "cancel"}.

The bus must never block or crash Jarvis. emit() returns immediately without connected
clients. A socket error disconnects only the affected client.
"""

import json
import os
import socket
import struct
import threading

from user_settings import read_accent_color


def socket_path():

    base = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"

    return os.path.join(base,"jarvis.sock")


class EventBus:

    def __init__(self):

        self.path = socket_path()
        self._server = None
        self._clients = []
        self._lock = threading.Lock()
        self._last = None
        self._decision = None
        self._text = None

    def start(self):

        try:

            if os.path.exists(self.path):
                os.unlink(self.path)

            server = socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
            server.bind(self.path)
            os.chmod(self.path,0o600)
            server.listen(2)

        except OSError as e:

            print(f"[!] Barramento de events desativado: {e}")
            return False

        self._server = server

        threading.Thread(target=self._accept,daemon=True).start()

        return True

    def _accept(self):

        while True:

            try:
                connection,_ = self._server.accept()
            except Exception:
                return

            try:

                # Sending has a 200 ms limit, so a stalled client never
                # keeps Jarvis awake.
                connection.setsockopt(
                    socket.SOL_SOCKET,
                    socket.SO_SNDTIMEO,
                    struct.pack("ll",0,200000)
                )

                # A client that connects during a conversation immediately gets
                # the current state.
                if self._last:
                    connection.sendall(self._encode(self._last))

                with self._lock:
                    self._clients.append(connection)

                # Restore live timers when the island reconnects.
                import timer_service
                for timer in timer_service.snapshot():
                    connection.sendall(self._encode({"event": "timer", **timer}))

                threading.Thread(
                    target=self._read,
                    args=(connection,),
                    daemon=True
                ).start()

            except Exception:
                self._remove(connection)

    def _read(self,connection):

        try:

            with connection.makefile("r",encoding="utf-8") as file:

                for line in file:

                    try:
                        message = json.loads(line)
                    except ValueError:
                        continue

                    action = message.get("action")

                    if action in ("confirm","cancel"):
                        self._decision = action

                    elif action == "timer_control":
                        import timer_service
                        timer_service.control(str(message.get("command", "")), str(message.get("id", "")))

                    elif action == "dashboard":
                        import dashboard_widgets
                        threading.Thread(target=dashboard_widgets.handle_action,
                            args=(str(message.get("kind", "")), str(message.get("command", "")),
                                  str(message.get("value", ""))), daemon=True).start()

                    elif action == "text":

                        typed = str(message.get("text") or "").strip()

                        if typed:
                            self._text = typed

        except Exception:
            pass

        finally:
            self._remove(connection)

    def _remove(self,connection):

        with self._lock:

            if connection in self._clients:
                self._clients.remove(connection)

        try:
            connection.close()
        except Exception:
            pass

    @staticmethod
    def _encode(message):

        return (
            json.dumps(message,ensure_ascii=False) + "\n"
        ).encode("utf-8")

    def has_clients(self):
        return bool(self._clients)

    def emit(self,type,**data):

        try:

            message = {"event": type,**data}

            if type in ("state","confirmation"):
                message["accent_color"] = read_accent_color()
                self._last = message

            with self._lock:
                clients = list(self._clients)

            if not clients:
                return

            packet = self._encode(message)

            for connection in clients:

                try:
                    connection.sendall(packet)
                except Exception:
                    self._remove(connection)

        except Exception:
            pass

    # --- decision from the interface (confirm/cancel button) ---

    def has_decision(self):
        return self._decision is not None

    def get_decision(self):

        decision = self._decision
        self._decision = None

        return decision

    def clear_decision(self):
        self._decision = None

    # --- text typed in the interface (treated as spoken input) ---

    def has_text(self):
        return self._text is not None

    def peek_text(self):
        """Peek at typed input without consuming it to detect 'stop'."""
        return self._text

    def get_text(self):

        text = self._text
        self._text = None

        return text

    def stop(self):

        try:
            if self._server:
                self._server.close()
        except Exception:
            pass

        with self._lock:
            clients = list(self._clients)

        for connection in clients:
            self._remove(connection)

        try:
            if os.path.exists(self.path):
                os.unlink(self.path)
        except OSError:
            pass


bus = EventBus()
emit = bus.emit