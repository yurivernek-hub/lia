#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickWindow>
#include <QLocalSocket>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTimer>
#include <QUrl>
#include <LayerShellQt/Window>

class IslandBridge : public QObject {
    Q_OBJECT
public:
    explicit IslandBridge(QObject *parent = nullptr) : QObject(parent) {
        connect(&socket, &QLocalSocket::readyRead, this, [this] {
            while (socket.canReadLine()) emit event(QString::fromUtf8(socket.readLine()).trimmed());
        });
        connect(&socket, &QLocalSocket::disconnected, this, [this] {
            emit event(QStringLiteral("{\"event\":\"state\",\"state\":\"sleeping\"}"));
        });
        connect(&retry, &QTimer::timeout, this, [this] {
            if (socket.state() == QLocalSocket::UnconnectedState) {
                if (++attempts >= 20) { QCoreApplication::quit(); return; }
                socket.connectToServer(qEnvironmentVariable("XDG_RUNTIME_DIR", "/tmp") + "/jarvis.sock");
            } else if (socket.state() == QLocalSocket::ConnectedState) attempts = 0;
        });
        retry.start(1000);
    }
    Q_INVOKABLE void send(const QString &action) {
        write({{"action", action}});
    }
    Q_INVOKABLE void dashboardAction(const QString &kind, const QString &command, const QString &value) {
        write({{"action", "dashboard"}, {"kind", kind}, {"command", command}, {"value", value}});
    }
    Q_INVOKABLE void sendText(const QString &text) {
        write({{"action", "text"}, {"text", text}});
    }
signals:
    void event(const QString &text);
private:
    void write(const QJsonObject &message) {
        if (socket.state() != QLocalSocket::ConnectedState) return;
        socket.write(QJsonDocument(message).toJson(QJsonDocument::Compact) + '\n');
        socket.flush();
    }
    QLocalSocket socket;
    QTimer retry;
    int attempts = 0;
};

int main(int argc, char **argv) {
    qputenv("QT_QPA_PLATFORM", "wayland");
    qputenv("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell");
    QGuiApplication app(argc, argv);
    app.setQuitOnLastWindowClosed(false);
    IslandBridge bridge;
    QQmlApplicationEngine engine;
    auto *screen = app.primaryScreen();
    if (!screen || argc < 2) return 1;
    const auto rect = screen->geometry();
    auto *context = engine.rootContext();
    context->setContextProperty("bridge", &bridge);
    context->setContextProperty("geoX", rect.x());
    context->setContextProperty("geoY", rect.y());
    context->setContextProperty("geoW", rect.width());
    context->setContextProperty("geoH", rect.height());
    engine.load(QUrl::fromLocalFile(QString::fromLocal8Bit(argv[1])));
    if (engine.rootObjects().isEmpty()) return 1;
    auto *window = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
    if (!window) return 1;
    auto *layer = LayerShellQt::Window::get(window);
    if (!layer) return 1;
    layer->setScope(QStringLiteral("lia-island"));
    layer->setLayer(LayerShellQt::Window::LayerOverlay);
    layer->setAnchors(LayerShellQt::Window::AnchorTop);
    layer->setExclusiveZone(-1);
    layer->setKeyboardInteractivity(LayerShellQt::Window::KeyboardInteractivityOnDemand);
    layer->setActivateOnShow(false);
    return app.exec();
}
#include "main.moc"
