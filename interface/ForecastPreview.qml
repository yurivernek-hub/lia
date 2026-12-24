import QtQuick

Item {
    id: preview
    property string city: ""
    property var report: ({})
    function value(n, suffix) {
        return n === undefined || n === null ? "—" : n + suffix
    }
    implicitHeight: content.implicitHeight
    height: implicitHeight

    Column {
        id: content
        width: parent.width
        spacing: 12

        Row {
            width: parent.width
            spacing: 12
            WeatherIcon {
                width: 52
                height: 52
                symbol: preview.report.icon || "☁"
                anchors.verticalCenter: parent.verticalCenter
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2
                Text {
                    text: preview.city || "Forecast"
                    textFormat: Text.PlainText
                    color: "#bdbdbd"
                    font.pixelSize: 13
                }
                Text {
                    text: preview.value(preview.report.temp, "°C")
                    color: "#ffffff"
                    font.pixelSize: 28
                    font.weight: Font.DemiBold
                }
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                spacing: 3
                Text {
                    text: preview.report.description || ""
                    textFormat: Text.PlainText
                    color: "#eeeeee"
                    font.pixelSize: 15
                }
                Text {
                    text: "Feels like " + preview.value(preview.report.feels_like, "°C")
                    color: "#a0a0a0"
                    font.pixelSize: 12
                }
            }
        }

        Text {
            width: parent.width
            text: "Humidity  " + preview.value(preview.report.humidity, "%")
                  + "     Wind  " + preview.value(preview.report.wind, " km/h")
            color: "#b6b6b6"
            font.pixelSize: 12
        }

        Rectangle { width: parent.width; height: 1; color: "#303030" }

        Row {
            width: parent.width
            spacing: 8
            Repeater {
                model: preview.report.days || []
                Rectangle {
                    required property var modelData
                    width: (content.width - 16) / 3
                    height: 108
                    radius: 12
                    color: "#191919"
                    Column {
                        anchors.centerIn: parent
                        spacing: 3
                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: modelData.day || ""
                            color: "#c4c4c4"
                            font.pixelSize: 12
                        }
                        WeatherIcon {
                            anchors.horizontalCenter: parent.horizontalCenter
                            width: 26
                            height: 26
                            symbol: modelData.icon || "☁"
                        }
                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: preview.value(modelData.max, "°") + " / " + preview.value(modelData.min, "°")
                            color: "#ffffff"
                            font.pixelSize: 13
                        }
                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: preview.value(modelData.rain, "%") + " rain"
                            color: "#91c7ff"
                            font.pixelSize: 11
                        }
                    }
                }
            }
        }
    }
}
