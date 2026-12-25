pragma Singleton
import QtQuick

// The design system: every colour, size and duration in the app comes from here. A palette is chosen in Settings > Look.
QtObject {
    id: root
    readonly property var keys: ["zamineo", "ember", "ocean", "emerald", "ruby", "gold", "graphite", "daylight", "paper"]
    readonly property var dark: ({
        light: false, text: "#f3f2f7", soft: "#bebcc9", faint: "#9694a4", good: "#7ecb9d", warn: "#ead06a", bad: "#f27d72", calm: "#94b4d6"
    })
    readonly property var bright: ({
        light: true, text: "#1b1a24", soft: "#474553", faint: "#5f5d6c", good: "#17694a", warn: "#7a5300", bad: "#b3261e", calm: "#2c5a86"
    })
    // ink: window, top and low: the wall, glass: panels, raised: menus, plate: chosen part of a switch, accent..: the one thing that matters on a screen,
    // glow: warm light in the corner, ray: light on the empty studio
    readonly property var palettes: ({
        zamineo: { ink: "#0b0a16", top: "#12101f", low: "#0a0914", glass: "#231f3b", raised: "#262240", plate: "#3a3560", accent: "#8f7dff", high: "#b9adff", deep: "#5f48dc", on: "#0f0a2a", glow: "#1b1140", ray: "#38248a" },
        ember: { ink: "#0b0c0e", top: "#0f1012", low: "#090a0b", glass: "#212125", raised: "#232429", plate: "#34353b", accent: "#f28a3a", high: "#ffac69", deep: "#b9560f", on: "#1c0f05", glow: "#261105", ray: "#57250a", text: "#f5f2ee", soft: "#bfbab4", faint: "#98938d" },
        ocean: { ink: "#07101a", top: "#0c1826", low: "#070e18", glass: "#17293c", raised: "#1a2e43", plate: "#274561", accent: "#3fa9f5", high: "#8ccfff", deep: "#1769a8", on: "#04121f", glow: "#04263c", ray: "#0b4a72" },
        emerald: { ink: "#07110d", top: "#0b1a14", low: "#060f0b", glass: "#152c23", raised: "#183227", plate: "#234a39", accent: "#34c98a", high: "#7fe5b8", deep: "#137a50", on: "#03150d", glow: "#042a1b", ray: "#0a5537" },
        ruby: { ink: "#13080c", top: "#1e0d13", low: "#11070a", glass: "#341722", raised: "#3a1a26", plate: "#562738", accent: "#f7617f", high: "#ff9fb2", deep: "#b02346", on: "#240610", glow: "#350a17", ray: "#6e1630" },
        gold: { ink: "#100d07", top: "#19150c", low: "#0e0b06", glass: "#2c2616", raised: "#312a18", plate: "#483e24", accent: "#e8b93c", high: "#ffdb7d", deep: "#8a6508", on: "#1d1502", glow: "#2b1f04", ray: "#5c430a" },
        graphite: { ink: "#0d0d0e", top: "#151516", low: "#0c0c0d", glass: "#28282b", raised: "#2b2b2f", plate: "#424247", accent: "#d9dade", high: "#f4f4f6", deep: "#64666e", on: "#121214", glow: "#161618", ray: "#3b3b41" },
        daylight: { ink: "#eceaf5", top: "#f3f1fb", low: "#e6e3f2", glass: "#ffffff", raised: "#ffffff", plate: "#ffffff", accent: "#6a4ff0", high: "#5236cf", deep: "#4a2fc4", on: "#ffffff", glow: "#cfc6ff", ray: "#c3b7ff" },
        paper: { ink: "#f1ece4", top: "#f7f3ec", low: "#ebe5db", glass: "#fffdfa", raised: "#fffdfa", plate: "#ffffff", accent: "#a9490a", high: "#97400a", deep: "#97400a", on: "#ffffff", glow: "#ffdcb8", ray: "#ffcf9f" }
    })
    function palette(name) { const p = palettes[name] || palettes.zamineo; return Object.assign({}, name === "daylight" || name === "paper" ? bright : dark, p) }

    readonly property string key: palettes[Store.settings.theme] ? Store.settings.theme : "zamineo"
    readonly property var p: palette(key)
    readonly property bool light: p.light
    function veil(alpha) { return light ? Qt.rgba(0.08, 0.06, 0.16, alpha) : Qt.rgba(1, 1, 1, alpha) }      // a thin layer that lifts a surface
    function sink(alpha) { return Qt.rgba(0, 0, 0, light ? alpha * 0.2 : alpha) }                            // a surface that lies deeper
    function film(c, a) { const x = Qt.color(c), k = light ? 1 : a; return Qt.rgba(x.r * k, x.g * k, x.b * k, a) }      // glass; in a dark room it is smoked glass
    function alpha(c, a) { const x = Qt.color(c); return Qt.rgba(x.r, x.g, x.b, a) }

    readonly property color ink: p.ink
    readonly property color well: light ? "#15141b" : Qt.darker(p.ink, 1.3)       // behind pictures: always dark
    readonly property color wallTop: p.top
    readonly property color wallLow: p.low
    readonly property color glow: p.glow
    readonly property color ray: p.ray
    readonly property color glass: film(p.glass, light ? 0.78 : 0.62)
    readonly property color sheet: film(p.glass, light ? 0.92 : 0.84)            // dialogs
    readonly property color note: film(p.raised, 0.95)                           // short messages
    readonly property color raised: p.raised
    readonly property color plate: p.plate
    readonly property color fill: veil(0.055)
    readonly property color fillHover: veil(0.095)
    readonly property color fillPress: veil(0.135)
    readonly property color track: veil(light ? 0.18 : 0.13)
    readonly property color line: veil(light ? 0.13 : 0.085)
    readonly property color lineStrong: veil(light ? 0.26 : 0.17)
    readonly property color knob: light ? p.accent : "#ebe6e0"
    readonly property color text: p.text
    readonly property color textSoft: p.soft
    readonly property color textFaint: p.faint
    readonly property color accent: p.accent
    readonly property color accentHigh: p.high                                    // accent that is still easy to read as text
    readonly property color accentDeep: p.deep
    readonly property color accentInk: p.on
    readonly property color accentFill: alpha(p.accent, 0.14)
    readonly property color accentLine: alpha(p.accent, 0.55)
    // meaning
    readonly property color good: p.good
    readonly property color warn: p.warn
    readonly property color bad: p.bad
    readonly property color calm: p.calm
    // on top of a picture the colours do not follow the palette: the plate there is dark in every theme
    readonly property color onPicture: "#f5f2ee"
    readonly property color picturePlate: Qt.rgba(0.04, 0.04, 0.05, 0.72)
    function overPicture(c) { return !light ? c : ({ [String(good)]: dark.good, [String(warn)]: dark.warn, [String(bad)]: dark.bad, [String(calm)]: dark.calm, [String(accentHigh)]: "#c9bfff", [String(textFaint)]: "#b9b7c4" })[String(c)] || onPicture }

    readonly property string family: Store.fa ? "Vazirmatn" : "Segoe UI Variable Text"
    readonly property string display: Store.fa ? "Vazirmatn" : "Segoe UI Variable Display"
    // Persian words in the English window (the language button, names of files): Segoe has no such letters, and Windows would
    // search all its fonts for them, which holds the window for about a second.
    function face(text, large) { return /[\u0600-\u06FF]/.test(text) ? "Vazirmatn" : large ? display : family }

    readonly property int small: 13
    readonly property int body: 14
    readonly property int strong: 15
    readonly property int heading: 18
    readonly property int title: 23
    readonly property int hero: 36

    readonly property int r1: 8
    readonly property int r2: 12
    readonly property int r3: 16
    readonly property int r4: 22

    readonly property int gap: 12
    readonly property int pad: 20
    readonly property int margin: 16

    readonly property int quick: 90
    readonly property int smooth: 130
    readonly property int slow: 170

    function severity(s) { return s === "high" ? bad : s === "medium" ? warn : calm }
    function tone(kind) { return kind === "error" ? bad : kind === "warning" ? warn : kind === "success" ? good : calm }
    function hex(c) { return Qt.color(c).toString().slice(-6) }
}
