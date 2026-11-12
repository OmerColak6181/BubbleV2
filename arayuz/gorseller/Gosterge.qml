import QtQuick
import QtQuick.Shapes

/*
  Gosterge.qml

  Tek bir dairesel gösterge (CPU/RAM/Disk gibi yüzdelik değerler için).
  Dosya adı "Gosterge" (büyük G) olduğu için aynı klasördeki diğer
  QML dosyaları bunu otomatik olarak <Gosterge>...</Gosterge> şeklinde
  kullanabiliyor - ayrı bir import satırına gerek yok.
*/

Item {
    id: kok
    property real yuzde: 0
    property string etiket: ""
    property color renk: "#a855f7"
    width: 84
    height: 84

    Shape {
        anchors.fill: parent
        ShapePath {
            strokeWidth: 5
            strokeColor: Qt.rgba(1, 1, 1, 0.08)
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            PathAngleArc {
                centerX: kok.width / 2
                centerY: kok.height / 2
                radiusX: kok.width / 2 - 6
                radiusY: kok.width / 2 - 6
                startAngle: -90
                sweepAngle: 359.9
            }
        }
        ShapePath {
            strokeWidth: 5
            strokeColor: kok.renk
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            PathAngleArc {
                centerX: kok.width / 2
                centerY: kok.height / 2
                radiusX: kok.width / 2 - 6
                radiusY: kok.width / 2 - 6
                startAngle: -90
                sweepAngle: 3.6 * kok.yuzde

                Behavior on sweepAngle {
                    NumberAnimation { duration: 500; easing.type: Easing.OutCubic }
                }
            }
        }
    }

    Text {
        anchors.centerIn: parent
        text: Math.round(kok.yuzde) + "%"
        color: "#f3e8ff"
        font.pixelSize: 15
        font.bold: true
    }

    Text {
        anchors.top: parent.bottom
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.topMargin: 4
        text: kok.etiket
        color: "#c4b5fd"
        font.pixelSize: 10
        font.letterSpacing: 1
    }
}
