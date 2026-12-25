pragma Singleton
import QtQuick

// Numbers and mixed-direction text. The only place that turns 123 into Persian digits.
QtObject {
    readonly property var persian: ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"]

    // Latin tokens such as 4K, H.264 or MP4 and addresses such as 127.0.0.1:8765 keep their digits, plain numbers become Persian.
    function t(text) {
        if (text === undefined || text === null) return ""
        const str = String(text)
        if (!Store.fa) return str
        const out = str.replace(/[A-Za-z0-9_.:\-\/]*[A-Za-z][A-Za-z0-9_.:\-\/]*|\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?|[0-9]/g,
                                m => m.length === 1 && m >= "0" && m <= "9" ? persian[m.charCodeAt(0) - 48] : m)
        // $0.12, 3840×2160 and 3 / 11 must not turn around inside a Persian line
        const safe = out.replace(/[$€£][۰-۹0-9.]+|[۰-۹0-9]+(\s?[×\/]\s?[۰-۹0-9]+)+/g, m => ltr(m))
        return /[\u0600-\u06FF]/.test(safe) ? "\u200F" + safe : safe
    }
    function n(value, digits) {
        const v = Number(value)
        const str = v.toFixed(digits === undefined ? 0 : digits)
        return Store.fa ? str.replace(/[0-9]/g, d => persian[d.charCodeAt(0) - 48]).replace(".", "٫") : str
    }
    function percent(x) { return Store.fa ? n(x * 100) + "٪" : n(x * 100) + "%" }
    function signed(x) {
        const v = Math.round(x * 100)
        return ltr((v > 0 ? "+" : v < 0 ? "\u2212" : "") + n(Math.abs(v)))
    }
    // The marks U+202A and U+202C keep a piece left to right, U+200F keeps two such pieces apart. Both fonts of the program have them;
    // they do not have the newer U+2066 and U+2069, and Windows would search all its fonts for those, which holds the window for about a second.
    function ltr(text) { return Store.fa ? "\u202A" + text + "\u202C\u200F" : /[\u0600-\u06FF]/.test(text) ? "\u202A" + text + "\u202C" : String(text) }
    function size(w, h) { return ltr(n(w) + "×" + n(h)) }
    function clock(seconds, withTenths) {
        const x = Math.max(0, seconds || 0)
        const h = Math.floor(x / 3600), m = Math.floor(x / 60) % 60, sec = Math.floor(x) % 60
        let str = (h ? h + ":" : "") + String(m).padStart(2, "0") + ":" + String(sec).padStart(2, "0")
        if (withTenths) str += "." + Math.floor((x % 1) * 10)
        return ltr(Store.fa ? str.replace(/[0-9]/g, d => persian[d.charCodeAt(0) - 48]).replace(".", "٫") : str)
    }
    // "{a} of {b}" style texts
    function f(template, values) {
        let str = String(template)
        for (const k in values) str = str.replace("{" + k + "}", values[k])
        return t(str)
    }
    function fileName(url) {
        const str = decodeURIComponent(String(url || ""))
        return str.replace(/[\\\/]+$/, "").split(/[\\\/]/).pop()
    }
    function folderUrl(path) { return path ? "file:///" + encodeURI(String(path).replace(/\\/g, "/")).replace(/#/g, "%23").replace(/\?/g, "%3F") : "" }
    function localPath(url) { return decodeURIComponent(String(url || "")).replace(/^file:\/{2,3}/, "").replace(/\//g, "\\") }
}
