# Zamineo: user manual

The program removes the room behind you from a phone video (Android or iPhone) and puts a studio picture or video there. No green screen is needed. Your face, voice and movements stay real. Everything runs on your own computer, and the original video is only read, never changed.

Programmer and creator: **George Smith**

## Install

1. Open `Zamineo_Setup_1.3.0.exe`.
2. If Windows shows "Windows protected your PC", choose **More info**, then **Run anyway**. The message appears because the program has no paid code signature.
3. Follow the pages and finish. A desktop shortcut is created.
4. On the first start, open **Settings** and put the project folder on a drive with plenty of free space.

An older version named Printivo AI Studio is removed by Setup. Your projects, settings and keys stay.

If the program is open during the installation, Setup says so and closes it. A video that is being processed continues from the same place next time.

### Portable version

`Zamineo_Portable_1.3.0.exe` installs nothing. Put it in a folder with at least 2 GB of free space, open it and press **Start**: the program is unpacked beside it into `Zamineo Portable` and starts. Next time the same file opens it at once. Settings and projects stay in `Data` inside that folder, so the whole folder can move to another drive or computer. Your original videos are not copied: take them along. API keys stay on the computer for safety. To keep the projects of an older portable version, copy its `Data` folder into the new folder before the first use. To remove the program, delete the folder. If you set up the virtual camera, remove it first in **Live**, tab **Send**. Take the exports and projects you need out of `Data` first, because they are deleted with it.

## Start, themes and colours

The logo and the name of the creator are shown for a few seconds at the start; one click skips them. The program starts in English. The button **فا** at the top changes it to Persian. The palette button at the top opens nine themes, seven dark and two light. One click changes the program at once, and the choice is kept. The colour of the program never changes the colour of your video.

## The five steps

1. **Video.** Drop the MOV or MP4 file from your phone (Android or iPhone, H.264 or HEVC, SDR or HDR) on the home page.
2. **Studio.** Pick a studio or add your own picture or video. You see yourself in it at once. A studio video that is shorter than yours starts again from the beginning.
3. **Smart processing.** Make the short preview first, then process the whole video. Pause, resume and cancel work at any time. When you close the program or cancel, the work goes on later at the same picture; after a crash or a power cut only the last few seconds are done again. You can start several projects one after the other: they wait in a list, and the arrows change the order. The card of every project says whether it runs or waits. Windows does not go to sleep by itself while a job runs; keep a laptop plugged in and open.
4. **Check.** Parts that got lost for a moment in a quick movement (a foot, a hand, hair) are brought back by the program itself, when the camera stood still. Compare before and after, step through frames and zoom in. The list shows moments where the measurements found something unusual. "Again" tries a second method and keeps it only if it measured better. The brush keeps or removes parts by hand. Automatic checks do not see everything, so watch the result yourself.
5. **Save.** The preset is YouTube 4K with your original sound. 1440p, 1080p, other frame rates, H.264, H.265 and a transparent ProRes file are available. The finished file is measured before it is called ready.

## Live

Choose **Live** in the menu. The camera picture gets the studio behind you at once. Nothing is saved or sent until you press **Record** or **Go live**.

1. Other programs that use the camera may stay open. If one of them has the camera, Zamineo takes the same picture together with it; only the size of the camera picture is then decided by that program. If the computer becomes slow, closing it helps.
2. Press **Turn the camera on**, choose a studio, and set size, place, blur, light and shadow in **Look**. All of it can be changed while recording or live.
3. A chair or another thing of your room stays in the picture? Press **Photo of the empty room** in **Look** and step out of the picture; the program counts five seconds down. Leave the chair where it is. Take the photo again when the camera has moved. If you hold something in exactly the colour of the chair, remove the photo with the cross.
4. A camera or microphone that you plug in shows up by itself. **Devices** holds camera, microphone, volume, sound delay, picture size and edge precision. The camera stays on when you open another page; a red dot in the menu shows it. The preview is mirrored for your comfort; recording and broadcast are not.

**Record** writes to the folder `Live` inside the export folder. After a crash the file is safe up to the last few seconds. Turn on **Also record the original camera picture** and you can send the same take through the five steps above later: the engine for files is more exact than the live one.

**YouTube:** open YouTube Studio from the tab **Send**, create a live stream there (the first time YouTube may need up to 24 hours to allow it), copy the stream key, save it in the program and press **Go live**. Who can see the stream is set in YouTube Studio; choose private for the first try. The program connects again by itself after a break, and recording goes on. Other services work with **Other address**.

**Zoom and OBS (Windows 11 only):** press **Set up the virtual camera** once; Windows asks for the administrator. Then switch it on and choose `Zamineo Camera` in the other program. Take the sound from your own microphone there. The version of the Microsoft Store comes without the virtual camera, because setting it up needs the administrator.

The number of pictures a second stands in the corner. Below 24 the program says what helps: more light, lighter edges, 720p, or closing other programs. Processing of files pauses while the camera is on and goes on afterwards.

## Pro mode

Pro mode adds the engine choice, processing size, edge and hair settings, edge stability, position and perspective of the studio, your own size and position, colour match, new light, exposure, warmth, light wrap and shadow. Settings that change how you look start switched off.

Two engines run on your own computer. "Stable video engine" is faster and chosen at the start. "Stable engine with finer edges" cuts hair, hands and clothing edges a second time in finer detail and makes the whole job about 10 times longer. Compare both with a short preview first.

Most changes show at once in the live view. To see them in motion, refresh the preview. On long videos only the part around the current moment is refreshed; the final file uses the settings everywhere. A different engine or processing size needs step 3 again. Videos smaller than 1080p are cut at 1080p at most; the program says so. The time needed is shown before you start: first as an estimate, after the first preview from the measured speed of your computer.

## Online services

They are optional and off at first. Before each paid job the program shows what is sent, where it goes, how long it is kept and the estimated cost. Nothing is sent until you tick both boxes. See `API_SETUP.md`.

## Say hello

Press the logo in the menu to open the page about the program and its creator. Come and have a look!

- YouTube: [@Printivo3D](https://www.youtube.com/@Printivo3D)
- Instagram: [@printivo3d.uk](https://www.instagram.com/printivo3d.uk/)
- E-mail: [George.Smith.uk1985@gmail.com](mailto:George.Smith.uk1985@gmail.com)

## Filming tips

Use a tripod and hold the phone sideways. Stand about one metre from the wall. Use even light from the front. Avoid a bright window behind you and clothes in the colour of the wall. Very fast hands are the hardest case because of motion blur.
