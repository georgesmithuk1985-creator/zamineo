# Troubleshooting

| What you see | Reason | What to do |
|---|---|---|
| "Windows protected your PC" | The program has no paid code signature | **More info**, then **Run anyway** |
| During the installation: "DeleteFile failed; code 5, Access is denied" | Version 1.0.0 did this when the program was still open | Use the newest version. Setup closes the program itself |
| The original video is no longer in its place | The file was moved or the drive is not connected | Connect the drive or use the button that finds the video. Only the same video is accepted |
| Processing is very slow | "Stable engine with finer edges" is chosen, or other programs use the graphics card (browser videos, webcam programs such as Camo Studio) | Choose "Stable video engine", close the other programs, judge the quality with the short preview and let the whole video run overnight. A smaller processing size is faster |
| Not enough free space | Long videos need tens of gigabytes of temporary space | Move the project folder to a larger drive in Settings, or delete old projects |
| "The processor is used" | The graphics card refused the model | Update the graphics driver. The work continues, only slower |
| The program or the computer stopped during the work | Power cut or Windows error | Open the program again. The work goes on where it was; after a power cut only the last few seconds are done again |
| The preview shows no picture | Windows cannot play that file directly | Wait until the viewing copy is ready |
| Hair or hands flicker slightly | Fast movement or little light | Raise the edge stability a little, or repair that moment with "again" or the brush |
| A thin line of the old room around you | The wall colour lies on the edge | Move the edge slightly inwards |
| An object of the room stays next to you | It was seen as attached to the body | Brush, mode "cut away" |
| A part of a hand or of an object you hold is missing | The engine did not count it as part of you | Brush, mode "keep" |
| A check of the finished file failed | One measurement differs from what was expected | Look at the item on the Exports page, play the file and save it again if needed |
| An online service does not work | Key, credit or monthly limit | Use the connection test. The monthly limit is zero until you set it |
| Live: the camera sends no picture | Cable, a camera that is switched off, or one whose own program is closed (such as Camo) | Check them or choose another camera in Devices. The program keeps trying by itself |
| Live: Windows does not let programs use the camera | The permission is off | Windows Settings, Privacy & security, Camera, allow desktop apps |
| The live picture stutters | Little light, or the computer is too slow | The program says which under the picture. In Devices choose Lighter or 720p |
| The broadcast does not connect | The key is wrong, or live streaming is not yet allowed on YouTube | Copy the key from YouTube Studio again |
| Zamineo Camera is missing in Zoom | Zoom was open before the camera was set up, or the camera is off in the program | Switch it on in Live, then close Zoom and open it again |

## Report file

Settings, About, save the report. It holds the computer's technical data and recent errors, no videos and no keys.

## Where the files are

- Projects, previews and exports: the folder chosen in Settings.
- The setting that remembers this folder: `C:\Users\<your name>\.zamineo` (`.printivo-ai-studio` when an older version was used)
- Keys: Windows Credential Manager.

Removing the program does not delete your projects or exports.
