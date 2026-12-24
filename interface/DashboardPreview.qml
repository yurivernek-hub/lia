import QtQuick

Item {
    id: preview
    property string kind: ""
    property string heading: ""
    property var report: ({})
    property var timerItem: ({})
    property real nowMs: 0
    function number(n, suffix) { return n === undefined || n === null ? "—" : n + suffix }
    function timeText() {
        var t = timerItem || {}
        var seconds = t.state === "running" ? Math.max(0, Math.ceil((t.deadline * 1000 - nowMs) / 1000)) : (t.remaining || 0)
        var h = Math.floor(seconds / 3600)
        var m = Math.floor(seconds % 3600 / 60)
        var s = seconds % 60
        function pad(n) { return n < 10 ? "0" + n : "" + n }
        return (h ? h + ":" : "") + pad(m) + ":" + pad(s)
    }
    implicitHeight: content.implicitHeight
    height: implicitHeight

    Column {
        id: content
        width: parent.width
        spacing: 10

        Row {
            spacing: 10
            Rectangle {
                width: 30; height: 30; radius: 15
                color: "#252525"
                Text {
                    anchors.centerIn: parent
                    text: ({calendar: "◷", news: "▤", timer: "◴", todos: "✓",
                            media: "♫", volume: "♪", system: "▥"})[preview.kind] || "•"
                    color: "#a4d7ff"
                    font.pixelSize: 18
                }
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: preview.heading
                textFormat: Text.PlainText
                color: "#ffffff"
                font.pixelSize: 17
                font.weight: Font.DemiBold
                elide: Text.ElideRight
                width: content.width - 40
            }
        }

        Flickable {
            width: parent.width
            height: Math.min(details.implicitHeight, 300)
            contentWidth: width
            contentHeight: details.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds

            Column {
                id: details
                width: parent.width
                spacing: 8

                Repeater {
                    model: preview.kind === "calendar" || preview.kind === "news" || preview.kind === "todos"
                           ? (preview.report.items || []) : []
                    Rectangle {
                        id: entry
                        required property var modelData
                        width: details.width
                        height: entryText.implicitHeight + 20
                        radius: 10
                        color: "#191919"
                        Column {
                            id: entryText
                            x: 12; y: 10
                            width: parent.width - 24 - (preview.kind === "todos" ? 34 : 0)
                            spacing: 4
                            Text {
                                width: parent.width
                                text: preview.kind === "news" ? (entry.modelData.headline || "")
                                    : preview.kind === "todos" ? (entry.modelData.title || "")
                                    : (entry.modelData.summary || "")
                                textFormat: Text.PlainText
                                color: preview.kind === "todos" && entry.modelData.done ? "#888888" : "#ffffff"
                                font.strikeout: preview.kind === "todos" && !!entry.modelData.done
                                font.pixelSize: 14
                                wrapMode: Text.Wrap
                            }
                            Text {
                                width: parent.width
                                visible: preview.kind !== "todos"
                                text: preview.kind === "news" ? (entry.modelData.source || "")
                                    : [entry.modelData.date, entry.modelData["start time"], entry.modelData.location].filter(Boolean).join(" · ")
                                textFormat: Text.PlainText
                                color: "#a0a0a0"
                                font.pixelSize: 12
                                wrapMode: Text.Wrap
                            }
                        }
                        Rectangle {
                            visible: preview.kind === "todos"
                            anchors.right: parent.right
                            anchors.rightMargin: 10
                            anchors.verticalCenter: parent.verticalCenter
                            width: 26; height: 26; radius: 13
                            color: "#303030"
                            Text { anchors.centerIn: parent; text: entry.modelData.done ? "✓" : "○"; color: "white" }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: bridge.dashboardAction("todos", entry.modelData.done ? "reopen" : "complete", entry.modelData.id)
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            enabled: preview.kind === "news" && /^https?:\/\//i.test(entry.modelData.link || "")
                            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: Qt.openUrlExternally(entry.modelData.link)
                        }
                    }
                }
                Text {
                    visible: (preview.kind === "calendar" || preview.kind === "news" || preview.kind === "todos")
                             && !(preview.report.items || []).length
                    width: parent.width
                    text: preview.report.raw || "No items"
                    textFormat: Text.PlainText
                    color: "#aaaaaa"
                    wrapMode: Text.Wrap
                    font.pixelSize: 14
                }

                Column {
                    width: parent.width
                    visible: preview.kind === "timer"
                    spacing: 10
                    Text {
                        text: preview.timeText()
                        color: "#ffffff"
                        font.pixelSize: 36
                        font.weight: Font.DemiBold
                    }
                    Text {
                        text: preview.timerItem.label || "Timer"
                        color: "#aaaaaa"
                        font.pixelSize: 13
                    }
                    Rectangle {
                        width: parent.width; height: 5; radius: 3; color: "#303030"
                        Rectangle {
                            width: parent.width * Math.max(0, Math.min(1, 1 -
                                (preview.timerItem.state === "running"
                                 ? Math.max(0, (preview.timerItem.deadline * 1000 - preview.nowMs) / 1000)
                                 : (preview.timerItem.remaining || 0)) / Math.max(1, preview.timerItem.duration || 1)))
                            height: parent.height; radius: 3; color: "#82c7ff"
                        }
                    }
                    Row {
                        spacing: 8
                        Repeater {
                            model: preview.timerItem.state === "finished" ? [] : [
                                preview.timerItem.state === "paused" ? "Resume" : "Pause", "Cancel"]
                            Rectangle {
                                required property string modelData
                                width: 80; height: 30; radius: 15; color: "#252525"
                                Text { anchors.centerIn: parent; text: parent.modelData; color: "white"; font.pixelSize: 12 }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: bridge.dashboardAction("timer", parent.modelData.toLowerCase(), preview.timerItem.id || "")
                                }
                            }
                        }
                    }
                }

                Column {
                    width: parent.width
                    visible: preview.kind === "media"
                    spacing: 8
                    Text { width: parent.width; text: preview.report.title || "No active player"; textFormat: Text.PlainText; color: "white"; font.pixelSize: 18; elide: Text.ElideRight }
                    Text { text: [preview.report.artist, preview.report.player, preview.report.status].filter(Boolean).join(" · "); textFormat: Text.PlainText; color: "#aaaaaa"; font.pixelSize: 13 }
                    Row {
                        spacing: 8
                        Repeater {
                            model: [{label:"◀", action:"previous"}, {label:"▶ / Ⅱ", action:"play-pause"}, {label:"▶|", action:"next"}]
                            Rectangle {
                                required property var modelData
                                width: 62; height: 30; radius: 15; color: "#252525"
                                Text { anchors.centerIn: parent; text: parent.modelData.label; color: "white" }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: bridge.dashboardAction("media", parent.modelData.action, "")
                                }
                            }
                        }
                    }
                }

                Column {
                    width: parent.width
                    visible: preview.kind === "volume"
                    spacing: 8
                    Text { text: preview.number(preview.report.volume, "%") + (preview.report.muted ? " · Muted" : ""); color: "white"; font.pixelSize: 22 }
                    Rectangle {
                        width: parent.width; height: 5; radius: 3; color: "#303030"
                        Rectangle { width: parent.width * Math.max(0, Math.min(100, preview.report.volume || 0)) / 100; height: 5; radius: 3; color: "#82c7ff" }
                    }
                    Row {
                        spacing: 8
                        Repeater {
                            model: ["−", "+", preview.report.muted ? "Unmute" : "Mute"]
                            Rectangle {
                                required property string modelData
                                width: 65; height: 30; radius: 15; color: "#252525"
                                Text { anchors.centerIn: parent; text: parent.modelData; color: "white" }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        var label = parent.modelData
                                        if (label === "Mute" || label === "Unmute")
                                            bridge.dashboardAction("volume", label.toLowerCase(), "")
                                        else
                                            bridge.dashboardAction("volume", "set", String(Math.max(0, Math.min(100, (preview.report.volume || 0) + (label === "+" ? 5 : -5)))))
                                    }
                                }
                            }
                        }
                    }
                }

                Column {
                    width: parent.width
                    visible: preview.kind === "system"
                    spacing: 8
                    Repeater {
                        model: [{label:"CPU", percent:preview.report.cpu, detail:""},
                                {label:"Memory", percent:preview.report.memory_percent,
                                 detail:preview.number(preview.report.memory_used_gib, " GiB") + " / " + preview.number(preview.report.memory_total_gib, " GiB")}]
                        Rectangle {
                            required property var modelData
                            width: parent.width; height: 46; radius: 10; color: "#191919"
                            Text { x: 10; y: 5; text: parent.modelData.label + "  " + preview.number(parent.modelData.percent, "%") + "  " + parent.modelData.detail; color: "white"; font.pixelSize: 12 }
                            Rectangle {
                                x: 10; y: 29; width: parent.width - 20; height: 4; radius: 2; color: "#303030"
                                Rectangle { width: parent.width * Math.max(0, Math.min(100, parent.parent.modelData.percent || 0)) / 100; height: 4; radius: 2; color: "#82c7ff" }
                            }
                        }
                    }
                    Repeater {
                        model: preview.report.batteries || []
                        Text {
                            required property var modelData
                            text: "Battery  " + preview.number(modelData.percent, "%") + " · " + modelData.status
                            color: "#cccccc"; font.pixelSize: 13
                        }
                    }
                    Text { visible: !(preview.report.batteries || []).length; text: "No battery detected"; color: "#aaaaaa"; font.pixelSize: 12 }
                }
            }
        }
    }
}
