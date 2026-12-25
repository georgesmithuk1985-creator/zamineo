# Zamineo: architecture and contract between modules

Windows desktop app. Python 3.13, PySide6 (Qt Quick / QML), ONNX Runtime (DirectML now, any NVIDIA card later), FFmpeg.
Dev run: `venv\Scripts\python -m printivo_studio` with `PYTHONPATH=src`.

## Ground rules
- No decorative or dead button, no fake progress, no invented score. Every number shown is `measured` or labelled `estimate`.
- The source video is opened read-only, never moved, changed or deleted. "Delete project" deletes only our own files.
- No paid request and no upload without an explicit per-job approval. Keys only in Windows Credential Manager (`keyring`).
- Engines whose licence forbids commercial use (MatAnyone, MatAnyone2, GVM, RMBG-2.0) must not be reachable from `src/`.
- Never load a whole video in RAM. Other renders run on this PC: tests stay small, one model at a time.
- Simple Persian and English texts. English code. No em dashes in UI texts.

## Folders
`src/printivo_studio/`
- `media/` probe, streaming decode/encode, `verify.py` output checks
- `engines/` matting engines + `registry.py`
- `pipeline/` composite, relight, temporal, corrections, quality
- `core/` paths, store (SQLite), jobs (worker process), worker entry
- `providers/` cloud services, credentials, budget
- `live/` camera, microphone, live studio picture, recording, broadcast, virtual camera (see `LIVE.md`)
- `ui/` `app.py` start-up, `controller.py` (the only Python object QML sees; `ui/live.py` hangs on it as `app.live`), `i18n/fa.json`, `i18n/en.json`, `icons.py`
- `qml/` all QML

## Data
`core/paths.py`: `config_dir()` = `~/.printivo-ai-studio` (small config only, NOT AppData); `data_root()` = config value, default
`~/Documents/Zamineo Data`. A library that an older version made (`Printivo AI Studio Data` on I: or in Documents) stays in use. Below it: `library.db`, `projects/<id>/`, `backgrounds/`, `exports/`, `logs/`.
Project files: `thumb.jpg`, `proxy.mp4` (SDR H.264 1080p + audio), `alpha/seg_00000.mkv` (FFV1 gray), `alpha/state_00000.npz`, `alpha/cuts.json`,
`alpha/stats.jsonl`, `pack.mp4`, `corrections/`.

**pack.mp4** is one H.264 video whose frame holds three 16:9 tiles stacked vertically: original (top), processed (middle), matte (bottom), plus the
original audio. One decoder feeds every view, so before/after can never drift apart. In QML: one `VideoOutput`, shown through `ShaderEffectSource.sourceRect`.
Before a pack exists, `proxy_url` (single picture) is shown.

## Controller contract (QML context property `app`)
Properties, all with notify signals:
- `S` map of texts for the current language; `language` "fa"/"en"; `rtl` bool; `proMode` bool
- `page` "home" "projects" "library" "processing" "live" "exports" "settings"; `step` 1..5 (import, studio, AI, preview, export)
- `system` {gpu, device, device_note, ram_free_gb, disk_free_gb, data_root, version, engine_name, warnings:[text]}
- `projects` [{id,name,thumb,created_text,duration_text,status,status_text,resolution}] status: new, preparing, ready, preview, processed, exported, failed
- `project` {} or {id,name,source_path,source_missing,thumb,proxy_url,pack_url,pack_is_preview,pack_start_frame,pack_frames,has_alpha,full_alpha,status,
  info:{width,height,fps,duration,duration_text,frames,codec,hdr,dolby_vision,vfr,audio,skipped_audio,summary}, background_id, background_url, look:{...},
  processing_height, engine, qc:{checked_frames,flagged,summary}}
- `categories` [{id,name,count,builtin}]; `backgrounds` [{id,name,category,url,thumb,favorite,kind:"image"|"video",builtin,width,height,scale,x,y,blur,license}]
- `engines` [{key,name,description,license,where:"local"|"cloud",available,reason,recommended,temporal}]
- `job` {active,kind,title,stage_text,progress 0..1,done,total,fps,eta_text,paused,can_pause,error_text,detail}; `queue` [{id,project_name,kind_text,status,status_text,progress}]
- `issues` [{id,frame,end_frame,time_text,kind,kind_text,severity:"high"|"medium"|"low",measured_text,status:"open"|"fixed"|"ignored"}]
- `corrections` [{id,frame,end_frame,time_text,mode}]
- `exportsList` [{id,project_name,path,file_name,url,thumb,size_text,resolution,fps,codec_text,duration_text,created_text,exists,verified,checks:[{name,ok,value,source:"measured"}]}]
- `providers` [{key,name,purpose,has_key,masked,status:"none"|"ok"|"error",status_text,price_text,retention_text,website,needs_url,url,enabled}]
- `budget` {limit,spent,remaining,spent_text,limit_text,ledger:[{time_text,provider,what,estimate_text,actual_text,status_text}]}
- `cloudQuote` {} or {provider,engine,estimate_text,unit_text,destination,retention_text,what_is_sent,over_limit,token}
- `stillUrl` string: composited still of the current frame, changes after every look edit (Pro mode live view)
- `settings` {data_root,language,default_engine,processing_height,low_priority,preview_seconds,auto_qc,confirm_delete}

Slots:
`setLanguage(s)`, `setProMode(b)`, `go(page)`, `goStep(n)`, `importVideo(url)`, `openProject(id)`, `closeProject()`, `renameProject(id,name)`, `deleteProject(id)`, `relinkSource(url)`,
`selectBackground(id)`, `importBackgrounds(urls,category)`, `renameBackground(id,name)`, `setBackgroundCategory(id,cat)`, `toggleFavorite(id)`, `removeBackground(id)`, `addCategory(name)`, `adjustBackground(id,scale,x,y,blur)`,
`setLook(key,value)`, `resetLook()`, `setEngine(key)`, `setProcessingHeight(h)`, `setStillFrame(frame)`,
`startPreview(startFrame)`, `startProcessing()`, `refreshPack()`, `pauseJob()`, `resumeJob()`, `cancelJob()`, `removeFromQueue(id)`, `moveInQueue(id,steps)` (-1 earlier, +1 later; only waiting jobs move),
`goToIssue`: QML seeks itself; `ignoreIssue(id)`, `reprocessIssue(id)`, `applyCorrection(frame,strokesJson,spanFrames)`, `undoCorrection(id)`, `runQualityCheck()`,
`startExport(optionsJson)`, `contact(kind)`, `copyContact(kind)` (kind: youtube, instagram, email; addresses in `ui/maker.py`), `openPath(p)`, `revealPath(p)`, `verifyExport(id)`, `removeExport(id)`,
`saveKey(provider,key)`, `removeKey(provider)`, `testProvider(provider)`, `setProviderUrl(provider,url)`, `setBudget(limit)`, `requestCloudQuote(engineKey)`, `approveCloud(token,consentUpload,consentCost)`, `declineCloud()`,
`generateBackgroundQuote(prompt)`, `setSetting(key,value)`, `chooseDataRoot(url)`, `saveDiagnostics()`.
Signals: `toast(kind, text)` kind: info, success, warning, error.

Export options JSON: {height:2160|1440|1080, fps:"source"|"24"|"25"|"30"|"60", codec:"h264"|"h265"|"prores4444", quality:"youtube"|"max"|"small"|"custom", bitrate_mbps:number, folder:url, alpha:bool}

Look keys (all floats unless noted): edge_shift -1..1, edge_soft 0..1, hair_detail 0..1, temporal 0..1, bg_blur 0..1, bg_scale 1..2, bg_x -1..1, bg_y -1..1, fg_scale 0.5..1.5, fg_x -0.5..0.5, fg_y -0.5..0.5,
color_match 0..1, relight 0..1, relight_angle -180..180, exposure -1..1, temperature -1..1, shadow 0..1, light_wrap 0..1.

## Worker process
`python -m printivo_studio --worker job.json` (frozen: `Zamineo.exe --worker job.json`). One JSON object per stdout line:
`{"type":"stage","key":"stage_matting"}`, `{"type":"progress","done":n,"total":m,"fps":f,"eta":s,"overall":0..1}`, `{"type":"note","key":..,"detail":..}`, `{"type":"done","result":{..}}`, `{"type":"error","key":"err_..","detail":".."}`.
Control: text file `<job.json>.control` with `run`, `pause` or `cancel`, read before every frame.

### The place where the work stopped (since 1.3.0)
- A matte is stored in pieces of 60 frames (2 s; `core/chunks.py`, `SEG`). A piece counts only when its state file exists. A power cut costs the unfinished piece and what was still being written behind it.
- "Cancel" and closing the window are gentle: the worker finishes the picture it is working on, ends the current piece there (`cuts.json`, `Layout`), saves the state of the network and leaves.
  The next run begins at exactly that picture. The window waits up to 25 seconds for this (`ui/runner.py`, `SAVING`).
- Projects of version 1.2 and earlier keep their pieces of 240 frames.
- `ProjectLock` lets only one worker write into a project.
- Repaired frames are patches beside the matte (`patch_<id>.mkv` and `.json`); the first matte is never overwritten.

### Queue (since 1.3.0)
- One job runs, the others wait in the order of `created` in the table `jobs`. `Store.move_job` changes places. A pause that comes after the last picture of a job counts for the next one.
- Texts of a running job are kept as keys with values, so they change with the language.

### Memory (since 1.3.0)
`core/flow.py`, `Memory`: when less than 1.3 GB of the computer's memory is free, the job saves its place, gives its memory back, waits up to 60 seconds for room and goes on with shorter queues and fewer decoder threads. The window says so.

## Live page
`app.live` (`ui/live.py`): `view` {session,camera,microphone,record,broadcast,virtual,active,on,sending,muted,error,hint,fps,...}, `options`, `level`, `recordings`.
The page needs the graphics card for itself: while the camera is on, a running job is paused and queued jobs wait; both go on by themselves afterwards. A job paused by the user stays paused.

## Speed (since 1.0.2)
- Every step of a job runs in its own thread (`core/flow.py`, `stage`): decode, matte, smoothing, measuring, light, picture, encoder.
  All work on the graphics card (ONNX Runtime and OpenCL) shares one lock, `_GPU` in `engines/rvm.py`.
- The picture is built with OpenCL (`pipeline/render_cl.py`), smoothing too (`engines/smooth_cl.py`). If the driver has no OpenCL or refuses it, the
  ONNX graph and the processor do the same work (difference at most 1 of 255, tested). `PRINTIVO_NO_OPENCL=1` switches it off.
- On DirectML the matting network runs in one piece for 16:9 pictures from 768 px width (`rvm_resnet50_768_fp16.onnx`). It is optional; other cards use the general network.
- Matte pieces after repairs and smoothing are kept as `alpha/smooth_00000_<settings>.mkv`. The export reads them when all are there, so it shows exactly what the preview showed.
- The worker runs one step above normal priority, FFmpeg at normal (since 1.3.0). Without this the graphics card waited for every hand-over when other programs were busy. The setting "Work quietly in the background" puts it below normal.
- Optical flow for the smoothing of edges uses the preset FAST (since 1.3.0): 0.001 to 0.006 grey levels of difference on the clips with a known matte.
- Videos below 1080 lines are cut at 1080 at most (`media/video_io.py`, `useful_height`); the window says so.
- A picture that is wider than 16:9 stands on the lower edge of the canvas (`bottom` in `alpha/meta.json`); mattes from older versions keep their centred place.

## Additions (lead, after the first draft)
- `project.proxy_url` is normally the source file itself (Qt plays HEVC/HDR directly). A converted proxy is made only if the player reports an error: slot `makeProxy()`.
- Easy mode, step 2: one switch "match light and colour with the studio": property `project.natural_match` (bool), slot `setNaturalMatch(bool)`. It is OFF by default,
  because the rule of this project is that everything that changes the presenter's look must be off by default. The text must say so in simple words.
- `qualityPresets` [{key:"fast"|"balanced"|"best", name, description}], `project.quality_preset`, slot `setQualityPreset(key)` (sets processing resolution and refinement; Pro mode).
- `project.estimate` {preview_text, full_text, export_text, measured: bool, disk_text}: time estimates from measured speed on this PC; empty texts until something was measured.
- Look defaults: everything 0 except edge_soft 0.1, hair_detail 0.5, temporal 0.5, light_wrap 0.15, bg_scale 1, fg_scale 1.
- Default for `app.resetLook()` = these defaults.
