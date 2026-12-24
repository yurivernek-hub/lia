import QtQuick

Canvas {
    id: icon
    property string symbol: "☁"
    onSymbolChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()
    onPaint: {
        var c = getContext("2d")
        c.clearRect(0, 0, width, height)
        c.save()
        c.scale(width / 48, height / 48)
        function sun(x, y, r) {
            c.strokeStyle = "#ffca62"
            c.fillStyle = "#ffca62"
            c.lineWidth = 2.5
            c.lineCap = "round"
            for (var i = 0; i < 8; i++) {
                var a = i * Math.PI / 4
                c.beginPath()
                c.moveTo(x + Math.cos(a) * (r + 3), y + Math.sin(a) * (r + 3))
                c.lineTo(x + Math.cos(a) * (r + 7), y + Math.sin(a) * (r + 7))
                c.stroke()
            }
            c.beginPath(); c.arc(x, y, r, 0, Math.PI * 2); c.fill()
        }
        function cloud() {
            c.fillStyle = "#b7c9db"
            c.beginPath()
            c.moveTo(11, 34)
            c.bezierCurveTo(2, 34, 2, 22, 11, 20)
            c.bezierCurveTo(14, 9, 30, 9, 34, 21)
            c.bezierCurveTo(44, 20, 48, 34, 38, 34)
            c.closePath(); c.fill()
        }
        if (symbol === "☀") {
            sun(24, 24, 10)
        } else if (symbol === "⛅") {
            sun(16, 15, 7)
            cloud()
        } else {
            cloud()
            c.lineCap = "round"
            if (symbol === "☂") {
                c.strokeStyle = "#70b7ff"; c.lineWidth = 2.5
                for (var j = 0; j < 3; j++) {
                    c.beginPath(); c.moveTo(15 + j * 9, 37)
                    c.lineTo(12 + j * 9, 43); c.stroke()
                }
            } else if (symbol === "⚡") {
                c.fillStyle = "#ffca62"
                c.beginPath(); c.moveTo(25, 29); c.lineTo(19, 39)
                c.lineTo(24, 39); c.lineTo(21, 47); c.lineTo(32, 35)
                c.lineTo(27, 35); c.lineTo(30, 29); c.closePath(); c.fill()
            } else if (symbol === "❄") {
                c.fillStyle = "#a4d9ff"
                for (var k = 0; k < 3; k++) {
                    c.beginPath(); c.arc(15 + k * 9, 40, 2, 0, Math.PI * 2); c.fill()
                }
            }
        }
        c.restore()
    }
}
