import QtQuick
import QtQuick.Particles

/*
  panel_arka_plan.qml

  Genişletilmiş panelin görsel katmanı - Python'daki QQuickWidget bunu
  yükler, arayuz/panel.py de üstüne (native QWidget olarak) sohbet
  alanı ve giriş kutusunu bindirir. Yani "sahne" burada, "form
  elemanları" hâlâ Python/QWidget tarafında - iki dünyanın en iyi
  yanları: GPU hızlandırmalı görsel + tanıdık/kararlı metin girişi.

  Üstteki saat + CPU/RAM/Disk göstergeleri GERÇEK sistem verisi -
  panel.py, psutil ile 2 saniyede bir cpuYuzde/ramYuzde/diskYuzde/
  saatMetni property'lerini günceller (bkz. panel.py:
  _sistem_verilerini_guncelle). Sahte/dekoratif sayı yok.

  konusuyor: Python tarafından set edilen bir property (bkz.
  panel.py: rootObject().setProperty("konusuyor", True/False)) -
  çekirdek bir mesajı işlerken True olur, halkalar hızlanır, merkez
  parıltı daha sık nabız atar. Jarvis'in birebir kopyası değil,
  kendi organik/yumuşak-hatlı yorumumuz - köşesiz, mor/lila tonlarda.
*/

Rectangle {
    id: kok
    anchors.fill: parent
    radius: 22
    property bool konusuyor: false
    property real cpuYuzde: 0
    property real ramYuzde: 0
    property real diskYuzde: 0
    property string saatMetni: "--:--"

    gradient: Gradient {
        orientation: Gradient.Vertical
        GradientStop { position: 0.0; color: "#1e0e38" }
        GradientStop { position: 0.55; color: "#140a28" }
        GradientStop { position: 1.0; color: "#0a0614" }
    }

    // kenar parıltısı - konuşurken belirginleşir
    Rectangle {
        anchors.fill: parent
        radius: parent.radius
        color: "transparent"
        border.width: 1.5
        border.color: Qt.rgba(0.66, 0.33, 0.97, kok.konusuyor ? 0.85 : 0.42)
        Behavior on border.color { ColorAnimation { duration: 400 } }
    }

    // üst şerit: saat + gerçek sistem göstergeleri
    Column {
        anchors.top: parent.top
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.topMargin: 16
        spacing: 12

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: kok.saatMetni
            color: "#e9d5ff"
            font.pixelSize: 22
            font.bold: true
            font.letterSpacing: 3
        }

        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 20

            Gosterge { yuzde: kok.cpuYuzde; etiket: "CPU"; renk: "#c084fc" }
            Gosterge { yuzde: kok.ramYuzde; etiket: "RAM"; renk: "#a855f7" }
            Gosterge { yuzde: kok.diskYuzde; etiket: "DİSK"; renk: "#9333ea" }
        }
    }

    // uzak parçacıklar - hafif nebula hissi, sabit/pahalı olmayan
    ParticleSystem {
        id: parcacikSistemi
        anchors.fill: parent
    }
    Emitter {
        system: parcacikSistemi
        anchors.fill: parent
        emitRate: 4
        lifeSpan: 7000
        lifeSpanVariation: 2500
        size: 5
        sizeVariation: 4
        velocity: AngleDirection { angle: 270; angleVariation: 60; magnitude: 6; magnitudeVariation: 5 }
    }
    ItemParticle {
        system: parcacikSistemi
        delegate: Rectangle {
            width: 5; height: 5; radius: 2.5
            color: "#c4b5fd"
            opacity: 0.45
        }
    }

    // katmanlı dönen ışık halkaları
    Item {
        id: halkaKatmani
        anchors.centerIn: parent
        anchors.verticalCenterOffset: 30
        width: parent.width * 0.66
        height: width

        Repeater {
            model: 3
            Rectangle {
                anchors.centerIn: parent
                width: halkaKatmani.width * (0.5 + index * 0.24)
                height: width
                radius: width / 2
                color: "transparent"
                border.width: 1.2
                border.color: Qt.rgba(0.78, 0.55, 0.98, 0.24 - index * 0.05)

                RotationAnimation on rotation {
                    from: 0; to: 360
                    duration: (kok.konusuyor ? 4200 : 9500) - index * 900
                    loops: Animation.Infinite
                    running: true
                }
            }
        }

        // merkez nabız - Bubble'ın "kalbi"
        Rectangle {
            id: merkezDis
            anchors.centerIn: parent
            width: kok.konusuyor ? 96 : 70
            height: width
            radius: width / 2
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.rgba(0.85, 0.7, 1.0, kok.konusuyor ? 0.5 : 0.26) }
                GradientStop { position: 1.0; color: Qt.rgba(0.85, 0.7, 1.0, 0.0) }
            }
            Behavior on width { NumberAnimation { duration: 450; easing.type: Easing.InOutSine } }

            Rectangle {
                anchors.centerIn: parent
                width: parent.width * 0.5
                height: width
                radius: width / 2
                gradient: Gradient {
                    GradientStop { position: 0.0; color: "#e9d5ff" }
                    GradientStop { position: 0.55; color: "#9333ea" }
                    GradientStop { position: 1.0; color: "#581c87" }
                }
                SequentialAnimation on opacity {
                    loops: Animation.Infinite
                    running: true
                    NumberAnimation { from: 0.7; to: 1.0; duration: kok.konusuyor ? 340 : 1300; easing.type: Easing.InOutSine }
                    NumberAnimation { from: 1.0; to: 0.7; duration: kok.konusuyor ? 340 : 1300; easing.type: Easing.InOutSine }
                }
            }
        }
    }
}
