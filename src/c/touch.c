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

#define SWIPE_SLOP 40
#define FLICK 150  // Pixels a second.

static ScrollLayer *s_scroll;  // NULL while the system does the swipes.
static SidewaysHandler s_on_sideways;
static void (*s_on_swipe)(bool right);
static enum { Undecided, Nothing, Scrolling, Sideways, Across } s_way;
static int s_base;  // Where the words were when the finger came down.
static struct { GPoint at; uint64_t ms; } s_trail[4];  // Where it was last, the newest first.

static void leave_trail(GPoint at, bool new) {
  if (!new) memmove(&s_trail[1], &s_trail[0], sizeof(s_trail) - sizeof(s_trail[0]));
  for (unsigned i = 0; i < (new ? ARRAY_LENGTH(s_trail) : 1); i++) {
    s_trail[i].at = at;
    s_trail[i].ms = now_ms();
  }
}

static GPoint speed(void) {
  int last = ARRAY_LENGTH(s_trail) - 1, ms = now_ms() - s_trail[last].ms;
  // One that stopped before letting go isn't a flick.
  if (ms < 1 || ms > 300) return GPointZero;
  return GPoint((s_trail[0].at.x - s_trail[last].at.x) * 1000 / ms, (s_trail[0].at.y - s_trail[last].at.y) * 1000 / ms);
}

static void scroll_to(int y, bool animated) {
  int end = layer_get_bounds(scroll_layer_get_layer(s_scroll)).size.h - scroll_layer_get_content_size(s_scroll).h;
  if (y < end) y = end;
  if (y > 0) y = 0;
  scroll_layer_set_content_offset(s_scroll, GPoint(0, y), animated);
}

static void follow(const TouchEvent *event, GPoint at) {
  if (event->type == TouchEvent_Touchdown) {
    s_way = event->non_navigational ? Nothing : Undecided;
    s_base = scroll_layer_get_content_offset(s_scroll).y;
    leave_trail(at, true);
    return;
  }
  int dx = at.x - s_down.x, dy = at.y - s_down.y;
  bool done = event->type == TouchEvent_Liftoff;
  if (!done) leave_trail(at, false);
  if (s_way == Undecided && (abs(dx) > TAP_SLOP || abs(dy) > TAP_SLOP)) {
    s_way = abs(dy) >= abs(dx) ? Scrolling : s_on_sideways(s_down, dx, false, 0) ? Sideways : Across;
  }
  if (s_way == Sideways) {
    s_on_sideways(s_down, dx, done, done ? speed().x : 0);
  } else if (s_way == Scrolling) {
    int fast = done ? speed().y : 0;
    if (!done || abs(fast) > FLICK) scroll_to(s_base + dy + fast / 4, done);
  } else if (s_way == Across && done && abs(dx) > SWIPE_SLOP) {
    s_on_swipe(dx > 0);
  }
}

void swipes_take(bool mine, ScrollLayer *scroll, SidewaysHandler on_sideways, void (*on_swipe)(bool right)) {
  // For the whole app: window_set_touch_bridge_disabled alone leaves the system's swipes on.
  app_touch_navigation_enable(!mine);
  if (mine && !s_scroll) s_way = Nothing;  // A finger that's already down belongs to the system.
  s_scroll = mine ? scroll : NULL;
  s_on_sideways = on_sideways;
  s_on_swipe = on_swipe;
}

static void on_touch(const TouchEvent *event, void *context) {
  GPoint at = GPoint(event->x, event->y);
  if (event->type == TouchEvent_Touchdown) {
    s_down = at;
    s_down_at = now_ms();
    if (s_on_down) s_on_down();
    // A finger that stops moving text isn't asking for anything else.
    s_possible = !event->non_navigational && s_down_at - s_moved_at > SETTLED_MS;
    if (s_scroll) follow(event, at);
    return;
  }
  if (abs(at.x - s_down.x) > TAP_SLOP || abs(at.y - s_down.y) > TAP_SLOP) s_possible = false;
  if (event->type == TouchEvent_Liftoff && s_possible && now_ms() - s_down_at < TAP_MS) {
    s_possible = false;
    s_on_tap(at);
  } else if (s_scroll) {
    follow(event, at);
  }
}

void taps_start(void (*on_tap)(GPoint at), void (*on_down)(void)) {
  s_on_tap = on_tap;
  s_on_down = on_down;
  s_possible = false;
  touch_service_subscribe(on_touch, NULL);
}

void taps_stop(void) {
  s_scroll = NULL;
  app_touch_navigation_enable(true);
  touch_service_unsubscribe();
}

#else  // Buttons do everything.
void taps_scrolled(ScrollLayer *scroll, void *context) {}
void taps_start(void (*on_tap)(GPoint at), void (*on_down)(void)) {}
void taps_stop(void) {}
void swipes_take(bool mine, ScrollLayer *scroll, SidewaysHandler on_sideways, void (*on_swipe)(bool right)) {}
#endif
