pragma Singleton
import QtQuick

// One cached copy of each controller property, so a binding never converts a whole map just to read one text.
QtObject {
    readonly property var s: app.S
    readonly property bool fa: app.language === "fa"
    readonly property bool rtl: app.rtl
    readonly property bool pro: app.proMode
    readonly property string page: app.page
    readonly property int step: app.step

    readonly property var system: app.system
    readonly property var settings: app.settings
    readonly property var projects: app.projects
    readonly property var project: app.project
    readonly property bool hasProject: !!project.id
    readonly property var info: project.info || ({})
    readonly property real fps: number(info.fps) || 30
    readonly property var look: project.look || ({})
    readonly property var estimate: project.estimate || ({})
    readonly property var categories: app.categories
    readonly property var backgrounds: app.backgrounds
    readonly property var engines: app.engines
    readonly property var qualityPresets: app.qualityPresets
    readonly property var job: app.job
    readonly property bool busy: !!job.active
    readonly property var queue: app.queue
    readonly property var issues: app.issues
    readonly property var corrections: app.corrections
    readonly property var exports: app.exportsList
    readonly property var providers: app.providers
    readonly property var budget: app.budget
    readonly property var quote: app.cloudQuote
    readonly property string still: app.stillUrl

    // the newest file saved from the open project
    readonly property var saved: exports.find(e => e.project_id === project.id || (!e.project_id && e.project_name === project.name)) || null
    readonly property var background: backgrounds.find(b => b.id === project.background_id) || null

    // default of every look key, as in the contract
    readonly property var lookDefaults: ({ edge_soft: 0.1, hair_detail: 0.5, temporal: 0.5, bg_scale: 1, fg_scale: 1 })
    function lookValue(key) { const v = look[key]; return v === undefined || v === null ? lookDefault(key) : v }
    function lookDefault(key) { const v = lookDefaults[key]; return v === undefined ? 0 : v }

    function number(x) { const p = String(x || 0).split("/"); return p.length === 2 ? Number(p[0]) / Number(p[1]) : Number(p[0]) }     // 30 or 30000/1001
    function categoryName(id) { const c = categories.find(x => x.id === id); return c ? c.name : "" }

    // why a step cannot be opened yet; empty when it can
    // the running job belongs to a project that is not the open one
    readonly property bool jobElsewhere: busy && !!job.project_id && job.project_id !== project.id
    readonly property bool jobMine: busy && hasProject && !jobElsewhere
    // why the open project cannot get one more job of these kinds; empty when it can. Jobs of other projects never stand in the way.
    function queued(kinds) { return queue.some(j => j.project_id === project.id && kinds.indexOf(j.kind) >= 0) ? s.blocked_queued : "" }
    function stepBlocked(n) {
        if (n <= 1) return ""
        if (!hasProject) return s.blocked_no_project
        if (n === 2) return project.source_missing ? s.blocked_source : ""
        if (!project.background_id) return s.blocked_no_studio
        if (n >= 4 && !project.has_alpha) return s.blocked_no_alpha
        return ""
    }
    function stepDone(n) {
        if (!hasProject) return false
        if (n === 1) return true
        if (n === 2) return !!project.background_id
        if (n === 3) return !!project.has_alpha
        if (n === 4) return !!project.full_alpha && (project.status === "processed" || project.status === "exported")
        return project.status === "exported" && !(saved && saved.recipe && saved.recipe !== project.recipe)
    }
}
