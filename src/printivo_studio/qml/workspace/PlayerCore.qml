import QtQuick
import QtMultimedia
import "../theme"

// One decoder, one texture. tiles = 3 for the packed preview (original, processed, matte), 1 for a single picture.
Item {
    id: root
    visible: false
    property alias source: player.source
    property int tiles: 1
    property real fps: 30
    property int startFrame: 0              // frame of the full video at position 0
    property real shape: 0                  // width / height as the film is meant to be seen, when it is known: phone films are often stored lying on their side
    property real volume: 0.8
    property bool muted: false
    readonly property var texture: shot
    readonly property bool ready: player.hasVideo && (player.mediaStatus === MediaPlayer.LoadedMedia || player.mediaStatus === MediaPlayer.BufferedMedia || player.mediaStatus === MediaPlayer.BufferingMedia || player.mediaStatus === MediaPlayer.EndOfMedia)
    readonly property bool loading: String(source) !== "" && !ready && player.error === MediaPlayer.NoError
    readonly property bool failed: player.error !== MediaPlayer.NoError
    readonly property bool playing: player.playbackState === MediaPlayer.PlayingState
    readonly property int duration: player.duration
    readonly property int position: player.position
    readonly property int frames: Math.max(1, Math.round(duration / 1000 * fps))
    readonly property int frame: startFrame + Math.min(frames - 1, Math.floor(position / 1000 * fps + 0.01))
    readonly property real seconds: (startFrame / fps) + position / 1000
    readonly property real aspect: shape > 0 ? shape : out.sourceRect.height > 0 ? out.sourceRect.width / (out.sourceRect.height / tiles) : 16 / 9
    readonly property real tileHeight: out.sourceRect.height / tiles
    signal broken()

    function toggle() { if (playing) player.pause(); else { if (position >= duration - 40) player.position = 0; player.play() } }
    function pause() { if (playing) player.pause() }
    function seekMs(ms) { player.position = Math.max(0, Math.min(duration - 1, ms)) }
    function seekFrame(f) { pause(); seekMs((f - startFrame + 0.5) / fps * 1000) }
    function stepBy(n) { seekFrame(Math.max(startFrame, Math.min(startFrame + frames - 1, frame + n))) }
    function holds(f) { return f >= startFrame && f < startFrame + frames }

    MediaPlayer {
        id: player
        videoOutput: out
        audioOutput: AudioOutput { volume: root.volume; muted: root.muted }
        onMediaStatusChanged: if (mediaStatus === MediaPlayer.LoadedMedia) pause()     // shows the first picture
        onErrorOccurred: root.broken()
    }
    VideoOutput {
        id: out
        readonly property bool turned: root.shape > 0 && sourceRect.height > 0 && (root.shape > 1) !== (sourceRect.width > sourceRect.height) && Math.abs(root.shape - 1) > 0.02
        readonly property real sw: turned ? sourceRect.height : sourceRect.width
        readonly property real sh: turned ? sourceRect.width : sourceRect.height
        readonly property real cut: Math.min(1, 1920 / Math.max(1, sw))
        width: Math.max(16, sw * cut)
        height: Math.max(9, sh * cut)
        fillMode: VideoOutput.Stretch
        endOfStreamPolicy: VideoOutput.KeepLastFrame
    }
    ShaderEffectSource {
        id: shot
        sourceItem: out
        width: out.width
        height: out.height
        textureSize: Qt.size(out.width, out.height)
        smooth: true
    }
}
