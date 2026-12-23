"""Dimensions of the v1 (four-bar) holder's insertion guide and push rod.  Printed PA12, like the holder.

With one bar in the holder every other bar is pulled toward it, so a bar held in the fingers swings off
line and snaps on.  model_v1_assembly.py: on its own line a bar feels under 0.5 N until its leading end is
within 5 mm of the holder's face, then up to 17 N sideways.  So the guide takes the whole bar while it
still feels nothing, and holds its line from there to home.

* GUIDE: a block screwed to the insertion face (four M3 x 12, brass), with a channel in line with each
  pocket, long enough for a whole bar.  A plug in the bore's mouth locates it.  Each channel's floor sits
  a little further out than its pocket's, so a bar pulled toward the bore drops into the pocket instead
  of catching on its edge; the other sides are covered by the pocket's lead-in.  The flange at the loading
  end keeps fingers back and carries N and S where the holder does.
* PUSH ROD: round, longer than the channel, so it reaches a bar that is home.  The pockets are blind: the
  end wall stops the bar.

The holder stands on its far face on a wooden or plastic bench, so the push is straight down and no
cradle is needed.  The holder's faces stay clear, so each bar's set screws go in while the rod still
holds it: they are what keeps it there.  v2's jig (jig_rev4.py) needs a cradle and pins as well.
"""

from __future__ import annotations

from magnet_holder import geometry as g

# --- channels
CHANNEL_W = 6.85                # square: over the widest bar the holder takes (6.60), 0.12 mm a side
FLOOR_STEP = 0.45               # channel floor outward of the pocket's
FLOOR_R = g.FLOOR_R + FLOOR_STEP
LEAD_IN = 1.0                   # chamfer at the loading end
CHANNEL_FILLET = 0.4
GUIDE_L = 32.0                  # holder's face to loading face

# --- body
FACE_T = 5.0                    # under the screw heads
FLANGE_HALF, FLANGE_T, FLANGE_R = 22.5, 4.0, 8.0
SCREW_CLEAR_D = 3.4
HEAD_D = 6.6                    # bore over an M3 socket head (5.5), for a long 2.5 mm key
PLUG_CLEAR = 0.20               # plug to bore, per side
PLUG_L = 5.0
PLUG_CHAMFER = 0.6
MIN_WEB = 1.5

# --- loading-face letters (tools/engraving.py: 7 mm Verdana Bold)
ENGRAVE = 1.0
LETTER_R = 17.8                 # their centre line from the axis
LETTER_X = 5.0                  # N and S either side of the top and bottom channels, as on the holder

# --- push rod
ROD_D = 5.5
ROD_CHAMFER = 0.5
ROD_SPARE = 3.0                 # handle to loading face with the bar home
ROD_L = GUIDE_L + g.OPEN_LIP + ROD_SPARE
HANDLE_D, HANDLE_L = 14.0, 40.0

ORDER = ("right", "left", "top", "bottom")      # model_v1_assembly.py


def channel(b: g.Bar) -> tuple[float, float]:
    """Centre of bar b's channel."""
    ux, uy, _, _ = g.pocket_frame(b)
    r = FLOOR_R + CHANNEL_W / 2
    return ux * r, uy * r


def letters() -> list[tuple[str, float, float]]:
    """(letter, x, y) on the loading face: each over the side of its bar that pole is on."""
    out = []
    for b in g.bars():
        ux, uy, _, _ = g.pocket_frame(b)
        if abs(ux) > 0.5:                                       # magnetised through the outer face
            out.append(("N" if b.mx * ux > 0 else "S", ux * LETTER_R, 0.0))
        else:
            s = 1.0 if b.mx > 0 else -1.0
            out += [("N", s * LETTER_X, uy * LETTER_R), ("S", -s * LETTER_X, uy * LETTER_R)]
    return out
