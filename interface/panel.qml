import QtQuick
import QtQuick.Window

Window {
    id: window
    visible: false
    color: "transparent"
    title: "LIA Dynamic Island"
    // Do not force "always on top": the KWin script (kde.py) keeps the
    // panel on top when it appears and releases it when you click another
    // window. The x/y values below apply only to X11.
    flags: Qt.FramelessWindowHint
           | (Qt.platform.pluginName === "xcb" ? Qt.Tool : 0)

    property bool expanded: false
    property bool closedManual: false
    width: expanded ? 570 : 300
    // Wayland must receive a nonzero surface size before the first frame.
    height: expanded ? Math.max(66, 90 + body.implicitHeight) : 52
    x: geoX + (geoW - width) / 2
    y: geoY

    property string state: "sleeping"
    property real levelTarget: 0
    property real levelSmooth: 0
    property real lastLevel: 0
    property string textUser: ""
    property string textResponse: ""
    property string descriptionCommand: ""
    property bool emailPreview: false
    property string emailTo: ""
    property string emailSubject: ""
    property string emailBody: ""
    property bool forecastPreview: false
    property string forecastCity: ""
    property var forecastData: ({})
    property string dashboardKind: ""
    property string dashboardTitle: ""
    property var dashboardData: ({})
    property var timers: ({})
    property string timerId: ""
    property bool timerExpanded: true
    property real nowMs: Date.now()
    readonly property var currentTimer: timers[timerId] || ({})
    readonly property bool hasTimer: !!currentTimer.id

    function timerClock() {
        var t = currentTimer
        var seconds = t.state === "running" ? Math.max(0, Math.ceil((t.deadline * 1000 - nowMs) / 1000)) : (t.remaining || 0)
        var h = Math.floor(seconds / 3600), m = Math.floor(seconds % 3600 / 60), s = seconds % 60
        function pad(n) { return n < 10 ? "0" + n : "" + n }
        return (h ? h + ":" : "") + pad(m) + ":" + pad(s)
    }

    function showTimer() {
        if (!hasTimer) return
        dashboardKind = "timer"
        dashboardTitle = "Timer"
        forecastPreview = false
        emailPreview = false
        expanded = timerExpanded
        revealIsland()
    }

    function updateTimer(m) {
        var copy = Object.assign({}, timers)
        if (m.state === "cancelled") {
            delete copy[m.id]
            timers = copy
            if (timerId === m.id) selectRemainingTimer()
            return
        }
        var isNew = !copy[m.id]
        if (m.state === "finished") m.expiresAt = Date.now() + 5000
        copy[m.id] = m
        timers = copy
        nowMs = Date.now()
        if (!timerId || !copy[timerId] || isNew) timerId = m.id
        if (isNew && m.state === "running") {
            timerExpanded = true
            showTimer()
        } else if (state === "sleeping" && dashboardKind !== "timer") {
            showTimer()
        }
    }

    function selectRemainingTimer() {
        var keys = Object.keys(timers)
        timerId = keys.length ? keys[keys.length - 1] : ""
        if (hasTimer && state === "sleeping") showTimer()
        else if (!hasTimer && dashboardKind === "timer") {
            dashboardKind = ""
            expanded = false
            if (state === "sleeping") { island.open = false; hideIsland.restart() }
        }
    }

    function expireFinishedTimers() {
        var copy = Object.assign({}, timers)
        var changed = false
        for (var key in copy) {
            if (copy[key].state === "finished" && copy[key].expiresAt <= Date.now()) {
                delete copy[key]
                changed = true
            }
        }
        if (!changed) return
        timers = copy
        if (!copy[timerId]) selectRemainingTimer()
    }

    readonly property var rotulos: ({
        sleeping: "LIA",
        awakened: "Yes?",
        listening: "Listening",
        transcribing: "Transcribing",
        thinking: "Thinking",
        speaking: "Speaking",
        awaiting_confirmation: "Awaiting confirmation",
        executing: "Executing",
        error: "Error"
    })

    property string accentName: "#67e8f9"
    readonly property color selectedAccent: accentName
    readonly property bool customAccent: accentName !== "#67e8f9"
    readonly property var accentChannels: [selectedAccent.r * 255, selectedAccent.g * 255, selectedAccent.b * 255]

    readonly property var cores: ({
        sleeping: [90, 105, 130],
        awakened: [60, 200, 255],
        listening: [60, 200, 255],
        transcribing: [80, 170, 255],
        thinking: [90, 150, 255],
        speaking: [120, 230, 255],
        awaiting_confirmation: [255, 176, 42],
        executing: [90, 255, 190],
        error: [255, 90, 90]
    })

    function colorCurrent() {
        return customAccent && state !== "error" && state !== "awaiting_confirmation"
                ? accentChannels : (cores[state] || cores.sleeping)
    }

    function tint(c, a) { return Qt.rgba(c[0] / 255, c[1] / 255, c[2] / 255, a) }

    // The island remains mapped while LIA is running, including when idle.
    function revealIsland() {
        hideIsland.stop()
        window.visible = true
        island.open = true
    }

    function closePanel() {
        window.expanded = false
        if (dashboardKind === "timer") timerExpanded = false
        field.focus = false
    }


    function handle(m) {
        if (m.accent_color) accentName = m.accent_color
        if (m.event === "state") {
            state = m.state
            if (state === "sleeping" || state === "awakened" || state === "error") {
                forecastPreview = false
                dashboardKind = ""
            }
            if (state === "sleeping" || state === "awakened" || state === "executing" || state === "error")
                emailPreview = false
            if (state === "error") expanded = true
            if (state === "sleeping") {
                expanded = false
                if (hasTimer) showTimer()
                else { island.open = false; hideIsland.restart() }
            } else {
                if (state === "awakened") {
                    expanded = false
                    textUser = ""
                    textResponse = ""
                    closedManual = false
                }
                if (state === "error") textResponse = m.message || "Error"
                revealIsland()
            }
        } else if (m.event === "level") {
            levelTarget = m.value
            lastLevel = Date.now()
        } else if (m.event === "timer" && m.id) {
            updateTimer(m)
        } else if (m.event === "widget" && m.data &&
                   ["calendar", "news", "todos", "media", "volume", "system"].indexOf(m.widget) >= 0) {
            dashboardKind = m.widget
            dashboardTitle = m.title || m.widget
            dashboardData = m.data
            forecastPreview = false
            emailPreview = false
            expanded = true
            revealIsland()
        } else if (m.event === "widget" && m.widget === "weather" && m.data) {
            dashboardKind = ""
            forecastCity = m.title || ""
            forecastData = m.data
            forecastPreview = true
            emailPreview = false
            expanded = true
            revealIsland()
        } else if (m.event === "user_speech") {
            textUser = m.text
            textResponse = ""
        } else if (m.event === "partial_response") {
            textResponse += m.text
            if (dashboardKind !== "timer" || timerExpanded) expanded = true
        } else if (m.event === "response_end") {
            textResponse = m.text
            if (m.text && (dashboardKind !== "timer" || timerExpanded)) expanded = true
        } else if (m.event === "confirmation") {
            descriptionCommand = m.description
            forecastPreview = false
            dashboardKind = ""
            emailPreview = m.tool === "enviar_email" && !!m.args
            if (emailPreview) {
                emailTo = m.args.to || ""
                emailSubject = m.args.subject || ""
                emailBody = m.args.body || ""
            }
            state = "awaiting_confirmation"
            expanded = true
            closedManual = false
            revealIsland()
        }
    }

    Connections {
        target: bridge
        function onEvent(text) { window.handle(JSON.parse(text)) }
    }

    Timer {
        id: hideIsland
        interval: 280
        onTriggered: if (window.state === "sleeping" && !window.hasTimer) window.visible = false
    }

    Timer {
        interval: 1000
        running: window.hasTimer
        repeat: true
        onTriggered: window.expireFinishedTimers()
    }
    Timer {
        interval: 250
        running: window.hasTimer && window.currentTimer.state === "running"
        repeat: true
        onTriggered: window.nowMs = Date.now()
    }

    Timer {
        interval: 33
        running: window.visible
        repeat: true
        onTriggered: {
            if (Date.now() - window.lastLevel > 160) window.levelTarget = 0
            window.levelSmooth += (window.levelTarget - window.levelSmooth) * 0.45
        }
    }

    Item {
        id: island
        property bool open: false
        width: window.width
        height: open ? (window.expanded ? 64 + body.implicitHeight + 24 : 52) : 0
        clip: true
        Behavior on height { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }

        // A single black surface joins the screen edge. The shoulders curve
        // inward from the edge, and the lower corners follow the capsule.
        Canvas {
            id: islandShape
            anchors.fill: parent
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onPaint: {
                var c = getContext("2d")
                c.clearRect(0, 0, width, height)
                if (height <= 0) return
                var shoulder = 14
                var r = Math.min(window.expanded ? 28 : 26, height / 2)
                var bottom = height
                c.fillStyle = "#000000"
                c.beginPath()
                c.moveTo(0, 0)
                c.quadraticCurveTo(shoulder, 0, shoulder, Math.min(10, height))
                c.lineTo(shoulder, Math.max(10, bottom - r))
                c.quadraticCurveTo(shoulder, bottom, shoulder + r, bottom)
                c.lineTo(width - shoulder - r, bottom)
                c.quadraticCurveTo(width - shoulder, bottom, width - shoulder, Math.max(10, bottom - r))
                c.lineTo(width - shoulder, Math.min(10, height))
                c.quadraticCurveTo(width - shoulder, 0, width, 0)
                c.closePath()
                c.fill()
            }
        }

        Item {
            id: statusBar
            x: 26
            y: 0
            width: island.width - 52
            height: window.expanded ? 60 : 50

            Item {
                id: waveform
                width: 44
                height: 34
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                Row {
                    anchors.centerIn: parent
                    spacing: 4
                    Repeater {
                        model: 5
                        Rectangle {
                            required property int index
                            width: 4
                            radius: 2
                            anchors.verticalCenter: parent.verticalCenter
                            // A fixed profile scales only with the measured audio level.
                            property real profile: [0.55, 0.85, 1.0, 0.8, 0.5][index]
                            height: 4 + 26 * Math.min(1, window.levelSmooth) * profile
                            color: window.tint(window.colorCurrent(), 1)
                        }
                    }
                }
            }

            Text {
                anchors.left: waveform.right
                anchors.leftMargin: 7
                anchors.right: action.left
                anchors.rightMargin: 6
                anchors.verticalCenter: parent.verticalCenter
                text: window.dashboardKind === "timer" && window.hasTimer
                      ? window.timerClock() + (window.currentTimer.state === "paused" ? " · Paused" : "")
                      : (window.rotulos[window.state] || "LIA")
                font.pixelSize: 15
                font.weight: Font.Medium
                color: "#ffffff"
                elide: Text.ElideRight
            }

            Item {
                id: action
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                width: 22
                height: 24
                Rectangle {
                    anchors.centerIn: parent
                    visible: window.dashboardKind === "timer" && window.hasTimer
                    width: 22; height: 22; radius: 11
                    color: "#303030"
                }
                Text {
                    anchors.centerIn: parent
                    text: window.expanded ? "⌃" : "⌄"
                    color: "#a0a0a0"
                    font.pixelSize: 15
                }
            }

            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    window.expanded = !window.expanded
                    if (window.dashboardKind === "timer") window.timerExpanded = window.expanded
                }
            }
        }

        Column {
            id: body
            x: 30
            y: 64
            width: island.width - 60
            spacing: 10
            visible: window.expanded

            Text {
                width: body.width
                visible: !window.emailPreview && !window.forecastPreview && window.dashboardKind === "" && text.length > 0
                text: window.textUser
                color: "#999999"
                font.pixelSize: 13
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
            }
            Flickable {
                width: body.width
                visible: !window.emailPreview && !window.forecastPreview && window.dashboardKind === "" && window.textResponse.length > 0
                height: Math.min(reply.implicitHeight, 260)
                contentWidth: width
                contentHeight: reply.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                onContentHeightChanged: contentY = Math.max(0, contentHeight - height)
                Text {
                    id: reply
                    width: parent.width
                    text: window.textResponse
                    color: "#ffffff"
                    font.pixelSize: 15
                    wrapMode: Text.Wrap
                }
            }
            DashboardPreview {
                width: body.width
                visible: window.dashboardKind !== ""
                kind: window.dashboardKind
                heading: window.dashboardTitle
                report: window.dashboardData
                timerItem: window.currentTimer
                nowMs: window.nowMs
            }
            ForecastPreview {
                width: body.width
                visible: window.forecastPreview
                city: window.forecastCity
                report: window.forecastData
            }
            EmailPreview {
                width: body.width
                visible: window.emailPreview && window.state === "awaiting_confirmation"
                recipient: window.emailTo
                subject: window.emailSubject
                message: window.emailBody
            }
            Column {
                width: body.width
                visible: window.state === "awaiting_confirmation"
                spacing: 8
                Text {
                    width: parent.width
                    visible: !window.emailPreview
                    text: "May I " + window.descriptionCommand + "?"
                    color: "#ffffff"
                    font.pixelSize: 14
                    wrapMode: Text.Wrap
                }
                Row {
                    spacing: 8
                    Repeater {
                        model: ["Confirm", "Cancel"]
                        Rectangle {
                            required property int index
                            required property string modelData
                            width: 90
                            height: 30
                            radius: 15
                            color: index === 0 ? "#ffffff" : "#242424"
                            Text {
                                anchors.centerIn: parent
                                text: parent.modelData
                                color: parent.index === 0 ? "#000000" : "#ffffff"
                                font.pixelSize: 12
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: bridge.send(parent.index === 0 ? "confirm" : "cancel")
                            }
                        }
                    }
                }
            }
            Rectangle {
                visible: !window.emailPreview && !window.forecastPreview && window.dashboardKind === ""
                width: body.width
                height: 34
                radius: 17
                color: "#1c1c1c"
                TextInput {
                    id: field
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 12
                    verticalAlignment: TextInput.AlignVCenter
                    color: "#ffffff"
                    font.pixelSize: 14
                    selectByMouse: true
                    clip: true
                    onAccepted: {
                        var message = text.trim()
                        if (!message) return
                        window.textUser = message
                        window.textResponse = ""
                        bridge.sendText(message)
                        text = ""
                    }
                }
                Text {
                    x: 12
                    anchors.verticalCenter: parent.verticalCenter
                    visible: field.text === "" && !field.activeFocus
                    text: "Type to LIA..."
                    color: "#888888"
                    font.pixelSize: 13
                }
            }
            Text {
                text: "Collapse"
                color: "#888888"
                font.pixelSize: 12
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: window.closePanel()
                }
            }
        }
    }
}
