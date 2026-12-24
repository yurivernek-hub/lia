import QtQuick

Item {
    id: preview
    property string recipient: ""
    property string subject: ""
    property string message: ""
    implicitHeight: header.height + metadata.height + messageArea.height + 20
    height: implicitHeight

    Row {
        id: header
        spacing: 10
        height: 32
        Image {
            width: 29
            height: 24
            anchors.verticalCenter: parent.verticalCenter
            source: "gmail-mark.svg"
            fillMode: Image.PreserveAspectFit
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: "Gmail"
            color: "#ffffff"
            font.pixelSize: 17
            font.weight: Font.DemiBold
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: "Review before sending"
            color: "#a0a0a0"
            font.pixelSize: 12
        }
    }

    Column {
        id: metadata
        y: header.height + 8
        width: parent.width
        spacing: 6
        Text {
            width: parent.width
            text: "To: " + preview.recipient
            textFormat: Text.PlainText
            color: "#c4c4c4"
            font.pixelSize: 13
            wrapMode: Text.Wrap
        }
        Text {
            width: parent.width
            text: preview.subject
            textFormat: Text.PlainText
            color: "#ffffff"
            font.pixelSize: 16
            font.weight: Font.DemiBold
            wrapMode: Text.Wrap
        }
    }

    Rectangle {
        id: messageArea
        y: metadata.y + metadata.height + 10
        width: parent.width
        height: Math.min(messageText.implicitHeight + 20, 210)
        radius: 12
        color: "#181818"
        Flickable {
            id: scroll
            anchors.fill: parent
            anchors.margins: 10
            contentWidth: width
            contentHeight: messageText.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            Text {
                id: messageText
                width: scroll.width
                text: preview.message
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                font.pixelSize: 14
                color: "#e5e5e5"
            }
        }
    }
}
