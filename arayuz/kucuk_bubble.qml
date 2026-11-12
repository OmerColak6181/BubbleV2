import QtQuick

/*
  kucuk_bubble.qml

  Ekranda her zaman duran küçük Bubble - panel_arka_plan.qml ile aynı
  görsel dilde (katmanlı mor parıltı, organik/köşesiz), sürekli
  "nefes alan" bir nabız animasyonu var. konusuyor property'si (bkz.
  arayuz/kucuk_bubble.py) Python tarafından set edilir - panel bir
  mesajı işlerken küçük Bubble da hızlanıp parlayarak "düşünüyorum"
  hissi verir.
*/

Item {
    id: kok
    property bool konusuyor: false

    Rectangle {
        anchors.centerIn: parent
        width: kok.konusuyor ? parent.width * 0.95 : parent.width * 0.8
        height: width
        radius: width / 2
        gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.rgba(0.66, 0.33, 0.97, kok.konusuyor ? 0.55 : 0.32) }
            GradientStop { position: 1.0; color: Qt.rgba(0.66, 0.33, 0.97, 0.0) }
        }
        Behavior on width { NumberAnimation { duration: 450; easing.type: Easing.InOutSine } }
    }

    Rectangle {
        id: govde
        anchors.centerIn: parent
        width: parent.width * 0.55
        height: width
        radius: width / 2
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#e9d5ff" }
            GradientStop { position: 0.5; color: "#9333ea" }
            GradientStop { position: 1.0; color: "#581c87" }
        }
        border.width: 1.2
        border.color: Qt.rgba(0.85, 0.7, 1.0, 0.5)

        SequentialAnimation on scale {
            loops: Animation.Infinite
            running: true
            NumberAnimation { from: 0.94; to: 1.0; duration: kok.konusuyor ? 320 : 1300; easing.type: Easing.InOutSine }
            NumberAnimation { from: 1.0; to: 0.94; duration: kok.konusuyor ? 320 : 1300; easing.type: Easing.InOutSine }
        }
    }
}
