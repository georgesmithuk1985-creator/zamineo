# Known limits

## Picture
- No background remover is perfect. Loose hair in front of a bright window, fast hands (motion blur), glass, smoke and
  thin tools can show errors. The quality control marks suspicious moments; it does not see everything.
- Things that stand on the table in front of you count as "room" unless you hold them. Bring them back with the brush.
- Lost parts are brought back by themselves only when the camera stands still and the room behind them was seen at another moment of the film. Fine loose hair is improved, not perfect.
- With several people in the picture, all of them are kept.
- A reflection of the old room in glasses or on shiny parts stays. The program never repaints the presenter.
- The new light is an estimate from a depth model. It is off at the start and best used lightly.
- A 1080p film saved as 4K is an enlargement. The program says so before saving.
- Dolby Vision and HDR films are saved as standard colour (BT.709). HDR output is not offered.

## Speed
- Without an NVIDIA card a long film in high quality takes many hours. Speeds: `HARDWARE.md`.
- The time shown before the first run is an estimate from the computer the program was made on; after the first preview it is measured.
- Other programs that use the graphics card (browser videos, webcam programs) make everything slower. The window says so when others use much of the processor.
- When less than 1.3 GB of the memory is free, a job saves its place and waits up to a minute for room. It then goes on more slowly with less memory.
- Bringing back lost parts needs extra time after the cutting. A clip of 3 seconds with a quick dance took 59 s instead of 25 s; in a long film at most a quarter of the pictures is looked at again. The estimate before the start does not contain this.
- Videos with fewer than 1080 lines are cut at 1080p at most. 4K was about 2 % more exact in our test.

## Live
- The live engine is a smaller network than the one for files: fine hair is softer, and very fast hands can lose a finger for a moment. A hand that the camera itself records blurred keeps a soft edge; more light helps.
- A chair or another thing of the room can stay in the picture until the empty room is photographed (tab "Look", one click).
- Relighting and the engine with finer edges are not offered live, they are too slow for it.
- 1080p at most, 30 pictures a second at most. On the test computer (Radeon 680M, other camera program running beside it): 20 to 30.
- A camera that another program is using is shared with it: Zamineo then gets the size the other program has chosen. Only the few cameras that exist in DirectShow alone must be free.
- The virtual camera needs Windows 11 (build 22000) and one permission of the administrator. It carries no sound. The version of the Microsoft Store comes without it.
- A graphics card with OpenCL is required.
- The interface tests use a clip in place of the camera; the camera part itself was measured with one real webcam and its microphone. The broadcast was tested with a receiver on the same computer in place of YouTube. See `LIVE.md` for what was not tested.

## Online services
- No paid request was ever made. The program was tested against the real services with wrong keys, against copies of
  their answers, and completely against its own server on this computer. The picture quality of VEED and Bria is unknown.
- What VEED and Bria keep on their own side is not stated by them. The program shows this before anything is sent.
- The rented graphics server was not tested on Linux, in Docker or with an NVIDIA card.

## Installation
- The program is not signed with a paid certificate. Windows SmartScreen may ask once: "More info", "Run anyway". A signature needs a paid certificate; `SHA256.txt` beside the Setup file shows whether the file is the original.
- Tested on Windows 11 on one computer. Windows 10 should work but was not tested.

## Still open
- The picture quality still has to be judged on original recordings from many different phones.
- If the process that does the work is ended by force (Task Manager, Setup), the graphics driver can very rarely keep it hanging. Its files stay locked until Windows is restarted; Setup notices this, changes nothing and says so.
