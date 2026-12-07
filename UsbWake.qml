pragma ComponentBehavior: Bound
import QtQuick
import Quickshell.Io
import qs.Ui
import qs.Commons as Commons

BarWidget {
    id: root
    moduleName: "io.github.akashanil-dev.usb-wake"
    implicitWidth: icon.implicitWidth
    implicitHeight: icon.implicitHeight

    property bool popupOpen: false
    property var snapshot: ({})
    property var pending: ({})
    property string message: ""
    readonly property bool dirty: Object.keys(pending).length > 0
    readonly property bool busy: scan.running || save.running
    readonly property bool ready: snapshot.active === true && snapshot.lid !== "unknown"
    // Omarchy exposes both theme groups as dynamic QtObjects.
    readonly property var fonts: Commons.Style.font
    readonly property var paletteTokens: Commons.Color.popups
    readonly property color ink: paletteTokens.text
    readonly property string helper: "/usr/lib/systemd/system-sleep/omarchy-usb-wake"

    Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

    function close() { popupOpen = false; if (message === "saved") message = "" }
    function refresh() {
        if (busy) return
        pending = {}
        message = ""
        scan.running = true
    }
    function choose(device: var, mode: string) {
        const next = Object.assign({}, pending)
        if (mode === device.mode) delete next[device.key]
        else next[device.key] = mode
        pending = next
        message = ""
    }
    function commit() {
        if (!ready || busy || !dirty) return
        save.command = ["/usr/bin/pkexec", helper, "set", JSON.stringify(pending)]
        save.running = true
    }

    Process {
        id: scan
        command: ["/usr/bin/python", "-I", decodeURIComponent(String(Qt.resolvedUrl("usb_wake.py")).replace(/^file:\/\//, "")), "status"]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const data = JSON.parse(text)
                    if (!Array.isArray(data.devices)) throw new Error("Invalid device list")
                    root.snapshot = data
                } catch (e) {
                    root.snapshot = {}
                    root.message = "failed"
                }
            }
        }
        onExited: code => { if (code !== 0) { root.snapshot = {}; root.message = "failed" } }
    }
    Process {
        id: save
        onExited: code => {
            root.message = code === 0 ? "saved" : "error"
            if (code === 0) root.pending = {}
            scan.running = true
        }
    }

    WidgetButton {
        id: icon
        anchors.fill: parent
        bar: root.bar
        text: "󰕓"
        tooltipText: strings.t("tip")
        onPressed: {
            root.popupOpen = !root.popupOpen
            if (root.popupOpen && !root.dirty && root.message !== "saved") root.refresh()
            else if (!root.popupOpen && root.message === "saved") root.message = ""
        }
    }

    component Label: Text {
        textFormat: Text.PlainText
        color: root.ink
        font.family: root.fonts.family
        font.pixelSize: root.fonts.body
        wrapMode: Text.WordWrap
    }

    PopupCard {
        id: card
        anchorItem: root
        bar: root.bar
        owner: root
        open: root.popupOpen
        contentWidth: card.fittedContentWidth(Commons.Style.space(410))
        contentHeight: card.fittedContentHeight(stack.implicitHeight, Commons.Style.space(540))

        Flickable {
            anchors.fill: parent
            clip: true
            contentHeight: stack.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            Column {
                id: stack
                width: parent.width
                spacing: Commons.Style.space(12)
                Item {
                    width: parent.width
                    height: title.implicitHeight
                    Label {
                        id: title
                        text: strings.t("title")
                        font.bold: true
                        font.pixelSize: root.fonts.subtitle
                    }
                    Label {
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        color: Commons.Color.accent
                        text: root.snapshot.lid === "closed" ? strings.t("closed")
                            : root.snapshot.lid === "open" ? strings.t("open") : ""
                    }
                }
                Label { width: parent.width; text: strings.t("intro"); opacity: 0.85 }
                Label {
                    width: parent.width
                    visible: text.length > 0
                    color: Commons.Color.warning
                    text: !root.snapshot.devices ? "" : root.snapshot.lid === "unknown" ? strings.t("unknown")
                        : !root.snapshot.installed ? strings.t("install") : !root.snapshot.active ? strings.t("inactive")
                        : root.snapshot.devices.length === 0 ? strings.t("none") : ""
                }
                Repeater {
                    model: root.snapshot.devices || []
                    delegate: Column {
                        id: row
                        required property var modelData
                        readonly property string mode: root.pending[modelData.key] || modelData.mode
                        width: stack.width
                        spacing: Commons.Style.space(6)
                        Rectangle { width: parent.width; height: 1; color: root.ink; opacity: 0.16 }
                        Label {
                            width: parent.width
                            font.bold: true
                            wrapMode: Text.WrapAnywhere
                            text: row.modelData.name
                        }
                        Label {
                            width: parent.width
                            opacity: 0.75
                            text: row.modelData.key.slice(0, 9) + "  ·  " + (!row.modelData.port
                                ? strings.t("offline") : row.modelData.key.includes("@s")
                                ? strings.t("serial") : strings.t("port").arg(row.modelData.port))
                        }
                        Row {
                            width: parent.width
                            spacing: Commons.Style.space(5)
                            Repeater {
                                model: ["system", "block", "allow"]
                                delegate: Button {
                                    required property string modelData
                                    width: (row.width - 2 * Commons.Style.space(5)) / 3
                                    text: strings.t(modelData)
                                    selected: row.mode === modelData
                                    bordered: true
                                    enabled: root.ready && !root.busy && (!!row.modelData.port || modelData === "system")
                                    opacity: enabled ? 1 : 0.55
                                    onClicked: root.choose(row.modelData, modelData)
                                }
                            }
                        }
                    }
                }
                Label {
                    width: parent.width
                    opacity: 0.85
                    color: root.message === "error" || root.message === "failed" ? Commons.Color.warning : root.ink
                    text: save.running ? strings.t("saving") : scan.running ? strings.t("wait")
                        : root.message ? strings.t(root.message) : strings.t("default")
                }
                Row {
                    width: parent.width
                    spacing: Commons.Style.space(8)
                    Button {
                        width: (stack.width - Commons.Style.space(8)) / 2
                        text: root.dirty ? strings.t("undo") : strings.t("refresh")
                        bordered: true
                        enabled: !root.busy
                        onClicked: root.refresh()
                    }
                    Button {
                        width: (stack.width - Commons.Style.space(8)) / 2
                        text: strings.t("apply")
                        selected: root.dirty
                        bordered: true
                        enabled: root.ready && root.dirty && !root.busy
                        opacity: enabled ? 1 : 0.5
                        onClicked: root.commit()
                    }
                }
            }
        }
    }
}
