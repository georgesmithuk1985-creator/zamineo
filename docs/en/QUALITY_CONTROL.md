# Quality control: what is measured, the limits, and the evidence

Three modules, only NumPy, OpenCV and FFmpeg:

| Module | Job |
| --- | --- |
| `pipeline/quality.py` | watches the matte while it is made and lists suspicious frames |
| `pipeline/corrections.py` | carries a brush correction to the neighbouring frames |
| `media/verify.py` | checks the finished file against what was ordered |

There is no overall score. Every issue holds a kind, a first and last frame, and the measured value next to its limit.
A finding is a hint for the eye, not a verdict. An empty list means "nothing above the limits below", not "perfect".

## 1. The matte monitor

`QualityMonitor(fps).update(frame_index, frame_rgb, alpha)` returns one plain dict per frame (a line of `alpha/stats.jsonl`).
`finish()` returns the issues. `analyse_stats(rows, fps)` gives the same issues from saved rows, so a limit can change
without a new analysis. Everything is measured on a copy with a short side of 360 pixels. The state has a fixed size and
survives a crash (`export_state`, `import_state`): the test suite stops in the middle of a defect and gets identical rows.

### How a frame is judged

1. **Motion.** Optical flow between the last picture and this one, in both directions. The last matte is moved along and compared
   with the new one. Each pixel gets a trust value: low when the two directions disagree or when the moved picture does not match.
2. **The empty room.** A running picture of the room is learned where the matte is empty. When a region vanishes from the matte
   and the picture there does not show the room, a part is missing. When a region appears and the picture there does show the
   room, it is an extra piece. This works in fast motion, where flow cannot be trusted. When more than 5 % of the visible room does
   not fit the learned one (moving camera, new light), this evidence is not used for that frame.
3. **Regions, not pixels.** Changes are grouped. A long thin strip along the outline is an edge change, not a missing part.
   A region stays marked while it is wrong, for at most 2 seconds, so a missing hand is one issue.

### Issues

| Kind | Measured value | Limit | Meaning |
| --- | --- | --- | --- |
| `empty` | matte area, % of the picture | below 1.0 | nobody found |
| `lost_part` | largest vanished region, % of the presenter | 0.22 | a hand, hair or cloth is missing |
| `hole` | largest hole that opened or closed, % of the presenter | 0.05 | a gap inside the body |
| `extra_blob` | largest separate island, % of the presenter | 0.06 | a piece of the room was kept |
| `area_jump` | largest region that appeared without motion, % of the presenter | 0.3 | for example a chair joins the body |
| `area_jump` | size change that motion does not explain, % of the presenter | 15.0 | the whole matte jumps |
| `flicker` | alpha that goes and comes back within 3 frames, worst tile, % | 11.0 | trembling edge |
| `flicker` | alpha change in one frame at a slow edge, worst tile, % | 24.0 | sudden edge step |
| `halo` | old room colour inside the outer edge, third worst tile, % | 45.0 | bright or coloured rim |

A tile is 40 x 40 pixels of the small copy (120 x 120 at 1080p). Findings of one kind that are at most 0.3 s apart become one issue.
When one defect causes several signals, only the leading one is listed. A grey value difference above 30.0 after motion means a
new shot: no comparison across it. `severity` only sorts the list (value divided by the limit, table `SEVERITY`).

`flicker` in a row is the mean change of the slow edges in percent. It is missing (`null`) when there is too little slow edge to measure.

## 2. Where the limits come from

**Clips.** Three 1080p clips with a known true matte (`samples/input/gt`, 60 frames each): 0000 a man who waves both arms fast, 0002 and
0003 calm speakers. Two mattes for each: the true one and the one made by Robust Video Matting. That is all the material there was.

**Defects.** Put in on purpose, 632 events in 212 runs, random places (seed 2). Three frames each, flicker eight frames.
Sizes are in 1080p pixels.

**How independent the numbers are.** Not fully. The first limits came from the same three clips with other places (seed 1). Part of the seed 2
runs, made with an earlier version, showed misses in clip 0000. The room comparison was added because of them, and seed 2 was then
run again. After the first look at the 54 clean versions the limits for `lost_part`, `hole`, `extra_blob` and `flicker` were raised a little (before that:
6 false issues in 4 versions). So the two big tables describe the fit to this material. The small table "Fresh places" was made last,
with new random places (seed 3) and nothing changed afterwards. It still uses the same three clips. No other video with a known matte was
available, so none of this is a promise for other videos.

### Limit against measurement

| Limit | Value | Highest value in 54 clean versions | Smallest defect tried: lowest value measured |
| --- | --- | --- | --- |
| lost_pct | 0.22 | 0.17 | piece of 30 px radius: 0.00; 45 px: 0.00 |
| hole_pct | 0.05 | 0.035 | hole of 10 px radius: 0.05; 16 px: 0.13 |
| blob_pct | 0.06 | 0.000 | island of 15 px radius: 0.12 |
| gain_pct | 0.3 | 0.05 | box of 90 px width: 0.00 |
| area_step_pct | 15.0 | 10.98 | a safety net, no defect of its own |
| flicker_reversal | 11.0 | 13.79 | ±1 px: 12.68; blur sigma 4: 10.23 |
| flicker_step | 24.0 | 29.41 | see 'edge jumps inwards' below |
| halo | 45.0 | 43.11 | 3 px too wide: 40.85; 6 px: 75.34 |

A lowest value of 0.00 means that at least one such defect in the fast clip was not measured at all. Those are the misses in the next table.

### Detection

"Found" means: an issue of the right kind overlaps the defect.

| Defect | Expected | 0000 (fast arms) | 0002 | 0003 |
| --- | --- | --- | --- | --- |
| piece of the outline cut away, radius 30 px | `lost_part` | 3 of 8 | 8 of 8 | 8 of 8 |
| piece of the outline cut away, radius 45 px | `lost_part` | 7 of 8 | 8 of 8 | 8 of 8 |
| piece of the outline cut away, radius 70 px | `lost_part` | 6 of 8 | 8 of 8 | 8 of 8 |
| piece of the outline cut away, radius 100 px | `lost_part` | 7 of 8 (8 with any kind) | 8 of 8 | 8 of 8 |
| raised arm removed | `lost_part` | 8 of 8 | - | - |
| hole, radius 10 px | `hole` | 5 of 8 | 8 of 8 | 8 of 8 |
| hole, radius 16 px | `hole` | 8 of 8 | 8 of 8 | 8 of 8 |
| hole, radius 25 px | `hole` | 6 of 8 | 8 of 8 | 8 of 8 |
| hole, radius 40 px | `hole` | 7 of 8 (8 with any kind) | 8 of 8 | 8 of 8 |
| island in the room, radius 15 px | `extra_blob` | 8 of 8 | 8 of 8 | 8 of 8 |
| island in the room, radius 25 px | `extra_blob` | 8 of 8 | 8 of 8 | 8 of 8 |
| island in the room, radius 40 px | `extra_blob` | 8 of 8 | 8 of 8 | 8 of 8 |
| island in the room, radius 60 px | `extra_blob` | 8 of 8 | 8 of 8 | 8 of 8 |
| box joined to the body, width 90 px | `area_jump` | 6 of 8 | 8 of 8 | 8 of 8 |
| box joined to the body, width 160 px | `area_jump` | 6 of 8 (8 with any kind) | 8 of 8 | 8 of 8 |
| box joined to the body, width 260 px | `area_jump` | 8 of 8 | 8 of 8 | 8 of 8 |
| empty matte | `empty` | 8 of 8 | 8 of 8 | 8 of 8 |
| whole edge breathes, ± 1 px | `flicker` | 4 of 4 | 4 of 4 | 4 of 4 |
| whole edge breathes, ± 2 px | `flicker` | 4 of 4 | 4 of 4 | 4 of 4 |
| whole edge breathes, ± 3 px | `flicker` | 4 of 4 | 4 of 4 | 4 of 4 |
| whole edge breathes, ± 4 px | `flicker` | 4 of 4 | 4 of 4 | 4 of 4 |
| whole edge breathes, ± 6 px | `flicker` | 4 of 4 | 4 of 4 | 4 of 4 |
| edge breathes in one place, ± 2 px | `flicker` | 2 of 4 | 4 of 4 | 4 of 4 |
| edge breathes in one place, ± 3 px | `flicker` | 4 of 4 | 4 of 4 | 4 of 4 |
| edge breathes in one place, ± 4 px | `flicker` | 4 of 4 | 4 of 4 | 4 of 4 |
| edge breathes in one place, ± 6 px | `flicker` | 2 of 4 (3 with any kind) | 4 of 4 | 4 of 4 |
| edge blurs every other frame, sigma 4 px | `flicker` | 1 of 4 | 4 of 4 | 4 of 4 |
| edge blurs every other frame, sigma 8 px | `flicker` | 4 of 4 | 4 of 4 | 4 of 4 |
| edge blurs every other frame, sigma 14 px | `flicker` | 4 of 4 | 4 of 4 | 4 of 4 |
| matte too wide by 3 px | `halo` | 2 of 2 | 1 of 2 (2 with any kind) | 1 of 2 |
| matte too wide by 6 px | `halo` | 2 of 2 | 2 of 2 | 2 of 2 |
| matte too wide by 9 px | `halo` | 2 of 2 | 2 of 2 | 2 of 2 |
| matte too wide by 14 px | `halo` | 2 of 2 | 2 of 2 | 2 of 2 |
| edge jumps inwards for 3 frames by 3 px | `flicker` | 0 of 8 (2 with any kind) | 3 of 8 | 4 of 8 |
| edge jumps inwards for 3 frames by 6 px | `flicker` | 7 of 8 (8 with any kind) | 8 of 8 | 8 of 8 |
| edge jumps inwards for 3 frames by 9 px | `flicker` | 6 of 8 (8 with any kind) | 8 of 8 | 8 of 8 |
| **all** | | **179 of 216** | **202 of 208** | **203 of 208** |

Together 584 of 632 (92.4 %) with the right kind, 595 of 632 (94.1 %) with any kind.

### Fresh places (seed 3, code and limits frozen)

Eleven of the defects above, made on both mattes of clip 0000 and on the Robust Video Matting mattes of 0002 and 0003.

| Clip | Found with the right kind | False alarms |
| --- | --- | --- |
| 0000 (fast arms) | 66 of 74 | 0 |
| 0002 and 0003 | 66 of 66 | 0 |

The misses in 0000: pieces cut from the outline 4 of 16, box 1 of 8, edge jump 6 px 1 of 8, local edge flicker 1 of 4, hole of 25 px 1 of 8.

### False alarms

* On the clean frames of the defect runs: **0** issues that touch no defect.
* On 54 clean versions of the clips (each of the six mattes: as filmed, mirrored, backwards, double speed, hand-held shake, slow pan,
  exposure swing of 12 %, noise in a dark room, 35 % contrast called "pale"): **4 issues in 2 of 54 clean versions (pale 0000 gt: flicker at frame 2, value 29.41, flicker at frame 13, value 24.67, flicker at frame 33, value 13.6; pale 0000 rvm: flicker at frame 33, value 13.79)**.
* Cuts between different clips: 6 of 6 recognised, no false issue. Grey value error at the cut 73 to 88, inside a shot at most 17.7.
* Jump cuts inside one shot (25 frames removed): not seen as a cut, 1 of 3 gave a one-frame `flicker` issue.

### Speed

The goal was below 60 ms per 1080p frame on 8 cores. **It was not reached reliably on the busy test PC.** Ryzen 7 6800H, 4 threads, other programs
used about 50 to 80 % of the processor. Median per frame in the runs with the final code:

| Clip | Medians of the separate runs |
| --- | --- |
| 0002 | 58, 66, 72 and 79 ms |
| 0000 | 66 and 95 ms |
| 0003 | 78 ms |

An idle PC was not available, so there is no number for one. The largest parts are the two optical flow passes and the comparison of the mattes.

## 3. Brush corrections

One stroke set on one frame is carried forwards and backwards with optical flow. Every step checks the picture against the painted
frame. Where trust falls, the correction fades. When less than 10 % of it is still trusted, it stops, so no ghost of a hand stays behind.
Only what the strokes really change is carried. While drawing the frame, a colour guided filter moves the soft border to the real edge.
Masks are stored compressed, one small file per correction.

Real test: clip 0000, the raised arm removed from the matte in frames 28 to 50, one rough stroke on frame 40.

| Frame | Missing before | Missing after | Repaired |
| --- | --- | --- | --- |
| 28 | 61564 px | 13538 px | 77 % |
| 31 | 81270 px | 29911 px | 61 % |
| 34 | 54120 px | 2345 px | 93 % |
| 40 (painted) | 67509 px | 5307 px | 89 % |
| 44 | 31803 px | 4405 px | 84 % |
| 46 | 15489 px | 14294 px | 10 % |
| 47 to 50 | | | 0 %, the arm swings too fast, following had stopped |

Wrongly added pixels: at most 773 in a carried frame, 714 in the painted one. Time: 11.6 s to follow 23 frames, 58 ms per corrected
1080p frame, both on the busy PC. For a fast hand, paint again every 5 to 10 frames.

## 4. The finished file

`verify_output(path, expected, quick=False)` returns rows `{name_key, ok, value, expected, source: "measured"}`. A check runs only for what was
ordered.

| Check | Rule |
| --- | --- |
| open, codec, size | read from the file, a hidden rotation is an error |
| frames | counted packets, equal to the order |
| frame rate, duration | from the time stamps, at most one tick and one frame of difference |
| time stamps | no double, missing or uneven step |
| audio, audio codec | present or absent as ordered |
| audio identical | when copied: every packet has the same MD5 as in the source |
| sound start | at most 25 ms from the source |
| sound end | at most one frame plus 45 ms from the source |
| decode | the whole file is decoded, no error, same number of pictures. `quick=True`: one second at the start, middle and end |
| black or empty pictures | contrast below 8 grey levels |
| frozen pictures | repeated pictures: at most 2 % (or 2 pictures) more than the source has, longest run at most 2 longer |
| colour tags | matrix, primaries, transfer, range |
| alpha | the alpha channel exists and the middle picture holds clear and solid areas |

**Frozen limit 2.5.** Largest block change between two live camera frames: at least 3.11 in all samples. A repeated frame after
encoding: at most 0.67 (CRF 16 to 17) and 2.22 (CRF 22, veryfast).

`conform_report(info)` tells how many frames are repeated or dropped when a phone video with a variable frame rate becomes constant. It reads
time stamps only. Pictures hidden by an edit list (a clip trimmed on the phone) are not counted, as in every player.

## 5. Lost parts come back by themselves (1.3.0)

The network can lose a foot, a hand or hair for some frames in a quick movement. After every whole matte the program looks at the frames in
which the monitor measured a loss of 0.25 % of the presenter or more (worst places first, at most an eighth of the film), and repairs them
without any setting (`pipeline/room.py`):

1. The empty room is learned from the film: the median of up to 24 pictures from three seconds before to three seconds after the place, without the presenter.
   When the camera moves (more than 4 grey levels of change in the empty room) or too little of the room is ever visible, nothing is done.
   This question comes first because it is cheap. When the three worst places have no empty room, the search ends for the whole film.
2. Whatever is not room, not shadow and touches a marked part belongs to the presenter. It is followed forwards and backwards through the frames, so it does not come and go.
3. The soft edge is calculated from the colour of the room and the colour of the presenter next to it.
4. The monitor measures the new matte. It is kept only when the measured problems are at most 70 % of before; the first matte stays in the project.

| Dance clip (`samples/input/public/sample2.mp4`, 96 frames) | Before | After |
|---|---|---|
| Lost parts, sum over all frames (% of the presenter) | 69.9 | 10.1 |
| Worst frame, foot | 15.25 % | 0.46 % |
| Worst frame, hair and head | 4.62 % | 1.73 % |

The three clips with a known right matte have no such place; nothing was changed in them.

**Time.** The repair itself takes about 36 ms for a frame, but the check has to see the three seconds before the place again and the touched pieces are
made again. The dance clip of 3 seconds needs 59 s instead of 25 s. So the search reads at most a quarter of a film (at least 600 frames). With a moving
camera it costs a few seconds. This time is kept apart from the speed per picture, so it does not spoil the estimate for the next film.
Corrections by hand always win over it.

## 6. Known limits

* Small leftovers can stay after an automatic repair: faint spots, or a dark place between moving legs.

* A defect that is there from the first frame and never changes is not found by `lost_part` or `area_jump`. The halo and island checks
  do not need a change and still work.
* Defects smaller than the limits are not listed. At 1080p that is a hole of about 9 px radius.
* In very fast motion in front of a part of the room that was never visible, a missing part can be missed. In clip 0000 about every fourth piece cut from the outline was not found.
* Flicker inside motion blur is not measured. The eye does not see it there either.
* A shift of the whole edge by 3 px is mostly missed ("edge jumps inwards" in the table). The halo check sees a matte that is too wide,
  not one that is too narrow.
* When presenter and room have nearly the same colour, halo and room evidence are weak and flicker can be reported too often.
* A second person or a held object that is not joined to the presenter counts as `extra_blob`.
* The sound check compares packets and times. It does not listen to the sound.
