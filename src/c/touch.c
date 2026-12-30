#include "touch.h"

#ifdef PBL_TOUCH

#define TAP_MS 400
#define TAP_SLOP 10
#define SETTLED_MS 150

static void (*s_on_tap)(GPoint at);
static void (*s_on_down)(void);
static GPoint s_down;
static uint64_t s_down_at;
static int s_last_y;
static uint64_t s_moved_at;
static bool s_possible;

static uint64_t now_ms(void) {
  time_t seconds;
  uint16_t ms = time_ms(&seconds, NULL);
  return (uint64_t)seconds * 1000 + ms;
}

void taps_scrolled(ScrollLayer *scroll, void *context) {
  int y = scroll_layer_get_content_offset(scroll).y;
  if (y != s_last_y) s_moved_at = now_ms();
  s_last_y = y;
}

static void on_touch(const TouchEvent *event, void *context) {
  GPoint at = GPoint(event->x, event->y);
  if (event->type == TouchEvent_Touchdown) {
    s_down = at;
    s_down_at = now_ms();
    if (s_on_down) s_on_down();
    // A finger that stops moving text isn't asking for anything else.
    s_possible = !event->non_navigational && s_down_at - s_moved_at > SETTLED_MS;
    return;
  }
  if (abs(at.x - s_down.x) > TAP_SLOP || abs(at.y - s_down.y) > TAP_SLOP) s_possible = false;
  if (event->type == TouchEvent_Liftoff && s_possible && now_ms() - s_down_at < TAP_MS) {
    s_possible = false;
    s_on_tap(at);
  }
}

void taps_start(void (*on_tap)(GPoint at), void (*on_down)(void)) {
  s_on_tap = on_tap;
  s_on_down = on_down;
  s_possible = false;
  touch_service_subscribe(on_touch, NULL);
}

void taps_stop(void) { touch_service_unsubscribe(); }

#else  // Buttons do everything.
void taps_scrolled(ScrollLayer *scroll, void *context) {}
void taps_start(void (*on_tap)(GPoint at), void (*on_down)(void)) {}
void taps_stop(void) {}
#endif
