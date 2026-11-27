import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: root

    readonly property var fallbackPalette: ({
        "surface": "#030303",
        "surfaceContainerLowest": "#000000",
        "surfaceContainer": "#070707",
        "surfaceContainerHigh": "#0b0b0b",
        "onSurface": "#e6e6e6",
        "onSurfaceVariant": "#ababab",
        "outline": "#767676",
        "outlineVariant": "#484848",
        "primary": "#c7c7c7",
        "onPrimary": "#1a1a1a",
        "primaryContainer": "#474747",
        "secondary": "#9d9d9d",
        "tertiary": "#fcf9f7",
        "error": "#d98883"
    })

    property string socketPath: (Quickshell.env("XDG_RUNTIME_DIR") || "/run/user/1000") + "/desktopc.sock"
    property var daemonState: ({
        "state": "unknown",
        "camera": false,
        "hand_present": false,
        "workspace": null,
        "last_gesture": "none",
        "config": {
            "gestures": { "number_hold_ms": 650, "mirror_x": true },
            "privacy": { "pause_on_lock": true },
            "ui": { "hud_enabled": true }
        }
    })
    property string previewSource: ""
    property bool settingsVisible: false
    property bool hudOpen: true

    readonly property var pal: {
        const source = root.daemonState && root.daemonState.palette
        return source && Object.keys(source).length > 0 ? source : root.fallbackPalette
    }
    function c(name) {
        const value = root.pal[name]
        return value ? value : (root.fallbackPalette[name] || "#e6e6e6")
    }
    function cfg(group, key, fallback) {
        const section = root.daemonState && root.daemonState.config ? root.daemonState.config[group] : null
        const value = section ? section[key] : undefined
        return value === undefined || value === null ? fallback : value
    }
    function num(group, key, fallback) { return Number(root.cfg(group, key, fallback)) }
    function stateLabel() {
        const s = root.daemonState.state || "unknown"
        return s.charAt(0).toUpperCase() + s.slice(1)
    }
    function stateColor() {
        const s = root.daemonState.state
        if (s === "active") return root.c("primary")
        if (s === "paused") return root.c("error")
        return root.c("onSurfaceVariant")
    }
    function active() { return root.daemonState.state === "active" }
    function send(command) {
        if (socket.connected) socket.write(JSON.stringify(command) + "\n")
    }
    function patch(section, values) {
        const payload = {}
        payload[section] = values
        root.send({ "cmd": "settings", "patch": payload })
    }
    function handleLine(line) {
        let msg
        try { msg = JSON.parse(line) } catch (e) { return }
        if (msg.type === "status") {
            root.daemonState = msg
        } else if (msg.type === "state") {
            const next = Object.assign({}, root.daemonState)
            next.state = msg.state
            root.daemonState = next
        } else if (msg.type === "preview") {
            if (msg.data) root.previewSource = "data:image/jpeg;base64," + msg.data
        }
    }

    component DcIcon: Text {
        property string glyph: ""
        property color tint: "#e6e6e6"
        text: glyph
        color: tint
        font.family: "Material Symbols Rounded"
        font.pixelSize: 20
        verticalAlignment: Text.AlignVCenter
        horizontalAlignment: Text.AlignHCenter
    }

    component DcIconButton: Rectangle {
        id: button
        property string glyph: ""
        property color fg: "#e6e6e6"
        property color hoverFill: Qt.rgba(1, 1, 1, 0.08)
        signal clicked()
        implicitWidth: 34
        implicitHeight: 28
        radius: 14
        color: "transparent"
        DcIcon {
            anchors.centerIn: parent
            glyph: button.glyph
            tint: button.fg
            font.pixelSize: 19
        }
        HoverHandler { id: hover }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: button.clicked()
        }
    }

    component DcSwitch: Rectangle {
        id: control
        property bool checked: false
        property color trackOn: "#c7c7c7"
        property color trackOff: "#0b0b0b"
        property color knobOn: "#1a1a1a"
        property color knobOff: "#ababab"
        signal toggled(bool value)
        implicitWidth: 44
        implicitHeight: 24
        radius: 12
        color: control.checked ? control.trackOn : control.trackOff
        border.width: 1
        border.color: control.checked ? "transparent" : "#484848"
        Behavior on color { ColorAnimation { duration: 180 } }
        Rectangle {
            width: 18
            height: 18
            radius: 9
            y: 2.5
            x: control.checked ? control.width - 20.5 : 2.5
            color: control.checked ? control.knobOn : control.knobOff
            Behavior on x { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: control.toggled(!control.checked)
        }
    }

    component DcStepper: Rectangle {
        id: stepper
        property int value: 0
        property int from: 0
        property int to: 1000
        property int step: 50
        property string suffix: ""
        property color fg: "#e6e6e6"
        property color bgColor: "#0b0b0b"
        signal changed(int value)
        implicitWidth: 132
        implicitHeight: 32
        radius: 16
        color: stepper.bgColor
        Row {
            anchors.fill: parent
            Item {
                width: 32
                height: parent.height
                DcIcon {
                    anchors.centerIn: parent
                    glyph: "remove"
                    tint: stepper.fg
                    font.pixelSize: 16
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: stepper.changed(Math.max(stepper.from, stepper.value - stepper.step))
                }
            }
            Text {
                width: parent.width - 64
                height: parent.height
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                text: stepper.value + stepper.suffix
                color: stepper.fg
                font.family: "Google Sans Flex"
                font.pixelSize: 12
                font.weight: 500
            }
            Item {
                width: 32
                height: parent.height
                DcIcon {
                    anchors.centerIn: parent
                    glyph: "add"
                    tint: stepper.fg
                    font.pixelSize: 16
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: stepper.changed(Math.min(stepper.to, stepper.value + stepper.step))
                }
            }
        }
    }

    component DcRow: RowLayout {
        id: row
        property string label: ""
        property string hint: ""
        default property alias trailing: slot.data
        Layout.fillWidth: true
        spacing: 12
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 1
            Text {
                text: row.label
                color: "#e6e6e6"
                font.family: "Google Sans Flex"
                font.pixelSize: 12
            }
            Text {
                visible: row.hint !== ""
                text: row.hint
                color: "#ababab"
                font.family: "Google Sans Flex"
                font.pixelSize: 10
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }
        RowLayout {
            id: slot
            spacing: 8
            Layout.alignment: Qt.AlignVCenter
        }
    }

    component DcSection: Rectangle {
        id: section
        default property alias content: body.data
        property string title: ""
        property string description: ""
        property color cardColor: "#070707"
        property color titleColor: "#e6e6e6"
        property color hintColor: "#ababab"
        Layout.fillWidth: true
        implicitHeight: shell.implicitHeight + 28
        radius: 16
        color: section.cardColor
        border.width: 1
        border.color: Qt.rgba(section.hintColor.r, section.hintColor.g, section.hintColor.b, 0.12)
        ColumnLayout {
            id: shell
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 14
            spacing: 10
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    text: section.title
                    color: section.titleColor
                    font.family: "Google Sans Flex"
                    font.pixelSize: 13
                    font.weight: 500
                }
                Text {
                    visible: section.description !== ""
                    text: section.description
                    color: section.hintColor
                    font.family: "Google Sans Flex"
                    font.pixelSize: 11
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
            }
            ColumnLayout {
                id: body
                Layout.fillWidth: true
                spacing: 8
            }
        }
    }

    Socket {
        id: socket
        path: root.socketPath
        connected: true
        parser: SplitParser {
            splitMarker: "\n"
            onRead: (data) => root.handleLine(data)
        }
        onConnectionStateChanged: {
            if (connected) root.send({ "cmd": "status" })
        }
    }

    Timer {
        interval: 2000
        running: true
        repeat: true
        onTriggered: root.send({ "cmd": "status" })
    }

    IpcHandler {
        target: "desktopc"
        function toggleSettings() { root.settingsVisible = !root.settingsVisible }
        function closeSettings() { root.settingsVisible = false }
        function toggleHud() { root.hudOpen = !root.hudOpen }
    }

    PanelWindow {
        id: hud
        anchors.bottom: true
        anchors.right: true
        margins.bottom: 16
        margins.right: 16
        implicitWidth: 340
        implicitHeight: 56
        color: "transparent"
        visible: root.cfg("ui", "hud_enabled", true) !== false

        WlrLayershell.namespace: "desktopc-hud"
        WlrLayershell.layer: WlrLayer.Top
        WlrLayershell.exclusionMode: ExclusionMode.Ignore

        Item {
            id: hudContainer
            anchors.fill: parent

        Rectangle {
            id: hudPill
            x: root.hudOpen ? 0 : hudContainer.width
            width: hudContainer.width - 24
            height: hudContainer.height
            radius: 22
            Behavior on x { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
            color: Qt.alpha(root.c("surfaceContainer"), hudHover.hovered ? 0.97 : 0.92)
            border.width: 1
            border.color: Qt.alpha(root.c("outlineVariant"), 0.4)
            Behavior on color { ColorAnimation { duration: 180 } }
            HoverHandler { id: hudHover }
            MouseArea {
                anchors.fill: parent
                onClicked: root.hudOpen = false
            }

            RowLayout {
                anchors.fill: parent
                anchors.margins: 5
                spacing: 10

                Rectangle {
                    width: 36
                    height: 36
                    radius: 18
                    color: Qt.alpha(root.c("primaryContainer"), 0.6)
                    DcIcon {
                        anchors.centerIn: parent
                        glyph: "back_hand"
                        tint: root.c("primary")
                        font.pixelSize: 19
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 3
                    RowLayout {
                        spacing: 7
                        Text {
                            text: "Desktopc"
                            color: root.c("onSurface")
                            font.family: "Google Sans Flex"
                            font.pixelSize: 13
                            font.weight: 500
                        }
                        Rectangle {
                            visible: root.daemonState.workspace !== null
                            implicitWidth: workspaceLabel.implicitWidth + 14
                            implicitHeight: 18
                            radius: 9
                            color: Qt.alpha(root.c("surfaceContainerHigh"), 0.9)
                            Text {
                                id: workspaceLabel
                                anchors.centerIn: parent
                                text: "ws " + (root.daemonState.workspace || "–")
                                color: root.c("onSurfaceVariant")
                                font.family: "Google Sans Flex"
                                font.pixelSize: 10
                                font.weight: 500
                            }
                        }
                    }
                    RowLayout {
                        spacing: 6
                        Rectangle {
                            width: 6
                            height: 6
                            radius: 3
                            color: root.stateColor()
                            Behavior on color { ColorAnimation { duration: 200 } }
                        }
                        Text {
                            text: root.stateLabel()
                            color: root.c("onSurfaceVariant")
                            font.family: "Google Sans Flex"
                            font.pixelSize: 11
                        }
                        Text {
                            text: "·"
                            color: root.c("outline")
                            font.family: "Google Sans Flex"
                            font.pixelSize: 12
                        }
                        Text {
                            text: root.daemonState.hand_present ? "hand" : "no hand"
                            color: root.daemonState.hand_present ? root.c("onSurface") : root.c("onSurfaceVariant")
                            font.family: "Google Sans Flex"
                            font.pixelSize: 11
                        }
                    }
                }

                DcIconButton {
                    glyph: root.active() ? "pause" : "play_arrow"
                    fg: root.c("onSurface")
                    hoverFill: Qt.alpha(root.c("surfaceContainerHigh"), 0.8)
                    onClicked: root.send({ "cmd": root.active() ? "pause" : "resume" })
                }
                DcIconButton {
                    glyph: "tune"
                    fg: root.c("onSurface")
                    hoverFill: Qt.alpha(root.c("surfaceContainerHigh"), 0.8)
                    onClicked: root.settingsVisible = true
                }
            }
        }
        }

        Rectangle {
            id: tab
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: 22
            height: 40
            radius: 10
            color: tabHover.hovered
                ? Qt.alpha(root.c("surfaceContainerHigh"), 0.98)
                : Qt.alpha(root.c("surfaceContainer"), 0.92)
            border.width: 1
            border.color: Qt.alpha(root.c("outlineVariant"), 0.4)
            HoverHandler { id: tabHover }
            DcIcon {
                anchors.centerIn: parent
                glyph: root.hudOpen ? "chevron_right" : "chevron_left"
                tint: root.c("onSurfaceVariant")
                font.pixelSize: 18
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.hudOpen = !root.hudOpen
            }
        }
    }

    FloatingWindow {
        id: settings
        visible: root.settingsVisible
        title: "Desktopc"
        implicitWidth: 680
        implicitHeight: 540
        color: "transparent"

        onVisibleChanged: {
            if (visible) {
                root.send({ "cmd": "status" })
                root.hudOpen = false
                reveal.restart()
            }
        }

        ParallelAnimation {
            id: reveal
            NumberAnimation {
                target: panel
                property: "opacity"
                from: 0
                to: 1
                duration: 200
                easing.type: Easing.OutCubic
            }
        }

        Rectangle {
            id: panel
            anchors.fill: parent
            color: root.c("surface")
            opacity: 0

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 14
                spacing: 10

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12
                    Rectangle {
                        width: 34
                        height: 34
                        radius: 17
                        color: Qt.alpha(root.c("primaryContainer"), 0.6)
                        DcIcon {
                            anchors.centerIn: parent
                            glyph: "back_hand"
                            tint: root.c("primary")
                            font.pixelSize: 18
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        Text {
                            text: "Desktopc"
                            color: root.c("onSurface")
                            font.family: "Google Sans Flex"
                            font.pixelSize: 16
                            font.weight: 500
                        }
                        Text {
                            text: "Pinch to switch workspace · hold fingers to jump · changes save automatically"
                            color: root.c("onSurfaceVariant")
                            font.family: "Google Sans Flex"
                            font.pixelSize: 11
                        }
                    }
                    Item { Layout.fillWidth: true }
                    DcIconButton {
                        glyph: "close"
                        fg: root.c("onSurfaceVariant")
                        hoverFill: Qt.alpha(root.c("surfaceContainerHigh"), 0.8)
                        onClicked: root.settingsVisible = false
                    }
                }

                Flickable {
                    id: flick
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentHeight: content.implicitHeight + 8
                    boundsBehavior: Flickable.StopAtBounds

                    ColumnLayout {
                        id: content
                        width: flick.width - 6
                        spacing: 9

                        DcSection {
                            title: "Status"
                            description: "Open palm starts control. Closed fist stops it."
                            DcRow {
                                label: "Control"
                                Text {
                                    text: root.stateLabel()
                                    color: root.stateColor()
                                    font.family: "Google Sans Flex"
                                    font.pixelSize: 11
                                    font.weight: 500
                                }
                            }
                            DcRow {
                                label: "Camera"
                                Text {
                                    text: root.daemonState.camera ? "Streaming" : "Unavailable"
                                    color: root.daemonState.camera ? root.c("onSurface") : root.c("error")
                                    font.family: "Google Sans Flex"
                                    font.pixelSize: 11
                                }
                            }
                            DcRow {
                                label: "Hand"
                                Text {
                                    text: root.daemonState.hand_present ? "Tracked · " + (root.daemonState.hand_size || 0) : "Not detected"
                                    color: root.c("onSurfaceVariant")
                                    font.family: "Google Sans Flex"
                                    font.pixelSize: 11
                                }
                            }
                        }

                        DcSection {
                            title: "Gestures"
                            description: "Pinch opens a terminal, 1–4 fingers jump workspaces. Both fists show the desktop; both palms close the focused window."
                            DcRow {
                                label: "Finger hold"
                                hint: "How long the pose must stay still."
                                DcStepper {
                                    from: 0
                                    to: 1500
                                    step: 50
                                    value: root.num("gestures", "number_hold_ms", 650)
                                    suffix: " ms"
                                    fg: root.c("onSurface")
                                    bgColor: root.c("surfaceContainerHigh")
                                    onChanged: (value) => root.patch("gestures", { "number_hold_ms": value })
                                }
                            }
                            DcRow {
                                label: "Mirror camera"
                                DcSwitch {
                                    checked: root.cfg("gestures", "mirror_x", true)
                                    trackOn: root.c("primary")
                                    trackOff: root.c("surfaceContainerHigh")
                                    knobOn: root.c("onPrimary")
                                    knobOff: root.c("onSurfaceVariant")
                                    onToggled: (value) => root.patch("gestures", { "mirror_x": value })
                                }
                            }
                        }

                        DcSection {
                            title: "Preview"
                            Rectangle {
                                Layout.fillWidth: true
                                implicitHeight: 160
                                radius: 16
                                color: root.c("surfaceContainerHigh")
                                clip: true
                                Image {
                                    anchors.fill: parent
                                    anchors.margins: 2
                                    fillMode: Image.PreserveAspectCrop
                                    source: root.previewSource
                                    visible: root.previewSource !== ""
                                    mirror: true
                                }
                                ColumnLayout {
                                    anchors.centerIn: parent
                                    visible: root.previewSource === ""
                                    spacing: 6
                                    DcIcon {
                                        Layout.alignment: Qt.AlignHCenter
                                        glyph: "videocam_off"
                                        tint: root.c("onSurfaceVariant")
                                        font.pixelSize: 24
                                    }
                                    Text {
                                        Layout.alignment: Qt.AlignHCenter
                                        text: "Waiting for camera"
                                        color: root.c("onSurfaceVariant")
                                        font.family: "Google Sans Flex"
                                        font.pixelSize: 12
                                    }
                                }
                            }
                            Timer {
                                interval: 1200
                                running: root.settingsVisible
                                repeat: true
                                onTriggered: root.send({ "cmd": "preview" })
                            }
                        }

                        DcSection {
                            title: "Privacy"
                            DcRow {
                                label: "Pause when session locks"
                                DcSwitch {
                                    checked: root.cfg("privacy", "pause_on_lock", true)
                                    trackOn: root.c("primary")
                                    trackOff: root.c("surfaceContainerHigh")
                                    knobOn: root.c("onPrimary")
                                    knobOff: root.c("onSurfaceVariant")
                                    onToggled: (value) => root.patch("privacy", { "pause_on_lock": value })
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
