# IBIS baseline shoot: how sharp are slow hand-held shots today?

Status: **steps ready, not shot yet.**

This shoot measures Nikon's own stabilization in your hands at slow shutter
speeds. Any stabilizer tuning has to beat this number, and it shows which
speeds to aim at. It needs no new module and no stabilizer chip reads or
writes: use your normal combined build (`a194c556`).

## Setup

- **Lens:** the 24-70 at **50 mm** (or a Z 50 mm prime). It has no lens VR,
  so the body does all the stabilizing. Keep 50 mm for every shot.
- **Subject:** still and full of fine detail, **at least 5 m away**: a
  bookshelf across a room, a brick wall, a textured building. Steady light,
  no wind if outside.
- **Exposure:** M mode, **f/8**, Auto ISO off. Find the ISO for a normal
  exposure at **1 s** (under normal room lamps that is about ISO 100), then
  double the ISO for each faster speed:

  | Shutter | 1 s | 1/2 | 1/4 | 1/8 | 1/15 | 1/30 | 1/60 |
  | --- | --- | --- | --- | --- | --- | --- | --- |
  | ISO (example) | 100 | 200 | 400 | 800 | 1600 | 3200 | 6400 |

  Being off by a little is fine; keeping it consistent is what matters.
- **Files:** RAW (NEF), alone or with JPEG.
- **Release:** single frame. Electronic front-curtain shutter on (Custom
  Settings menu).
- **Focus:** autofocus once on the subject, then switch to manual focus so it
  never changes. Don't zoom or refocus for the rest of the shoot.
- Pixel shift off, trap focus off.

## Steps (about 30 minutes, about 90 shots)

1. **Tripod, before:** Vibration reduction **Off**, 2 s self-timer. Four
   shots at each of the 7 speeds (28 shots).
2. **Hand-held:** take the camera off the tripod and stand where it was.
   Vibration reduction **Normal**, self-timer off. Five shots at each speed,
   from 1/60 down to 1 s (35 shots).
   - Same stance every time: elbows in, eye to the viewfinder.
   - Half-press for about a second, then press gently.
   - Don't throw away blurry shots; they are the data.
3. **Tripod, after:** repeat step 1 (28 shots).
4. Bring the card back.

## What I will do with it

I score every hand-held frame for blur against the tripod frames at the same
speed, then find the speed where about half of your hand-held shots are
sharp. The tuning test then compares Nikon's stabilization with a tuned
version at 7 speeds around that point, switching between the two every few
frames and logging which frame got which. That test needs its own safety
analysis and your typed OK before anything goes on the card.
