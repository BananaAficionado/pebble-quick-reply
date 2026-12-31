#pragma once
#include <pebble.h>

// Taps anywhere on a window. The system scrolls a ScrollLayer with a finger but drops taps on it.
// Call from the window's appear and disappear handlers. `on_down` is for any touch at all, and can be NULL.
void taps_start(void (*on_tap)(GPoint at), void (*on_down)(void));
void taps_stop(void);
// The ScrollLayer's content_offset_changed_handler.
void taps_scrolled(ScrollLayer *scroll, void *context);

// A finger moving sideways from `from`, by `dx` so far. False if there's nothing there to move. When `done`, it has let go
// at `speed` pixels a second.
typedef bool (*SidewaysHandler)(GPoint from, int dx, bool done, int speed);
// The system takes every swipe to the right for the back button, and to the left for select. With `mine`, this does the
// scrolling instead, and moves things sideways. Any other swipe goes to `on_swipe`. Call it again once nothing is left to move.
void swipes_take(bool mine, ScrollLayer *scroll, SidewaysHandler on_sideways, void (*on_swipe)(bool right));
