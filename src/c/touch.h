#pragma once
#include <pebble.h>

// Taps anywhere on a window. The system scrolls a ScrollLayer with a finger but drops taps on it.
// Call from the window's appear and disappear handlers. `on_down` is for any touch at all, and can be NULL.
void taps_start(void (*on_tap)(GPoint at), void (*on_down)(void));
void taps_stop(void);
// The ScrollLayer's content_offset_changed_handler.
void taps_scrolled(ScrollLayer *scroll, void *context);
