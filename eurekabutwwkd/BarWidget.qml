pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Io
import qs.Ui

BarWidget {
  id: root
  moduleName: "io.github.veigapunk.eurekabutwwkd"

  readonly property string tool: {
    const url = Qt.resolvedUrl("bin/eurekabutwwkd").toString()
    if (url.startsWith("file://"))
      return decodeURIComponent(url.slice(7))
    return "eurekabutwwkd"
  }

  property string chip: "\uf249"

  readonly property bool opened: false
  function open() { root.launch("capture") }
  function close() {}
  function toggle() { root.launch("capture") }
  function closeForPopoutSwitch() {}

  function launch(mode) {
    Quickshell.execDetached([root.tool, mode])
  }

  function refresh() {
    if (!probe.running)
      probe.running = true
  }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  Process {
    id: probe
    command: [root.tool, "waybar"]
    running: true
    stdout: StdioCollector {
      onStreamFinished: {
        const line = text.trim()
        try {
          const parsed = JSON.parse(line)
          if (parsed.text)
            root.chip = "\uf249 " + parsed.text
        } catch (error) {
        }
      }
    }
  }

  Timer {
    interval: 30000
    running: true
    repeat: true
    onTriggered: root.refresh()
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: root.chip
    tooltipText: "Local notes"
    onPressed: function(buttonCode) {
      if (buttonCode === Qt.RightButton)
        root.launch("list")
      else if (buttonCode === Qt.LeftButton)
        root.launch("capture")
    }
  }
}
