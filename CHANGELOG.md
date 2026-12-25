# Changelog

## 1.3.1 (beta), December 2026

Prepared for the Microsoft Store, with one repair.

- Repaired: when a job was stopped in its first seconds, a small lock file could stay behind. From then on every job waited about a minute and then drew without the graphics card.
- The program can be packed for the Microsoft Store (`packaging/msix.ps1`). That version comes without the virtual camera, because setting it up needs the administrator.
- New page: [privacy policy](PRIVACY.md).

## 1.3.0 (beta), December 2026

The first public version.

**New**
- Several projects can wait in a queue, and you can change their order.
- Feet, hands and hair that get lost for a moment in a quick movement are brought back automatically when the camera stood still.
- Live page: take a photo of the empty room, and a chair or other things of the room disappear.
- An older export shows that the project was changed after it was made.

**Better**
- About a fifth faster per frame when other programs keep the processor busy.
- When you close the program, almost no finished work is lost.
- Less memory is used, and a job waits when memory runs short.
- The time estimate is more accurate.

**Repaired**
- Upright phone videos looked stretched in the player.
- The top bar was cut off in small windows.
- A running job kept the old language after a language change.
