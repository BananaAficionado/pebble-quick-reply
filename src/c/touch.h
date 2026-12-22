#pragma once
#include <pebble.h>

// Taps anywhere on a window. The system scrolls a ScrollLayer with a finger but drops taps on it.
// Call from the window's appear and disappear handlers.
void taps_start(void (*on_tap)(GPoint at));
void taps_stop(void);
// The ScrollLayer's content_offset_changed_handler.
void taps_scrolled(ScrollLayer *scroll, void *context);
