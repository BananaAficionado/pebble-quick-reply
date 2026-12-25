#include "ui.h"

// What moves while the watch waits. Everything is worked out from how long it has been waiting, so a slow frame only
// looks less smooth.

// A speech bubble hops from side to side and turns over in the air: on the left somebody is typing, on the right the
// reply is written. Each time it leaves, what was said stays behind, and moves up to make room.
#define ENTER 320
#define CROUCH 160
#define AIR 520
#define LAND 380
#define HOP 1300  // It stands still for the rest of it.
#define JUMP FIT(34, 30, 22)
#define SIZE FIT(1400, 1350, 1050)  // Beside the icon it shrinks to, 1000.
#define BODY(size) times(23, size)
#define SLOT (BODY(SIZE) + FIT(8, 7, 6))
#define ACROSS FIT(144, 148, 112)
#define SAID 3  // How many stay in sight.

static int wave(int p) { return sin_lookup(TRIG_MAX_ANGLE * p / 1000) * 1000 / TRIG_MAX_RATIO; }  // One turn is 1000.
static int clamp(int p) { return p < 0 ? 0 : p > 1000 ? 1000 : p; }
static int times(int a, int b) { return a * b / 1000; }
static int slowing(int p) { int left = 1000 - clamp(p); return 1000 - times(times(left, left), left); }

// Without colours, what the other person says is outlined instead.
static bool outlined(bool mine) { return MONO && !mine; }

// What the other person says is halfway between the bubble and what's behind it, or grey if that would hardly show.
static GColor theirs(GColor bubble, GColor back) {
  if (MONO) return back;
  GColor out = back;
  out.r = (back.r + bubble.r + 1) / 2;
  out.g = (back.g + bubble.g + 1) / 2;
  out.b = (back.b + bubble.b + 1) / 2;
  return abs(brightness(out) - brightness(back)) < 4 ? brightness(back) > 9 ? GColorLightGray : GColorDarkGray : out;
}

// Whichever of the two is easier to read on `paper`.
static GColor ink_on(GColor paper, GColor a, GColor b) {
  return abs(brightness(a) - brightness(paper)) >= abs(brightness(b) - brightness(paper)) ? a : b;
}

typedef struct {
  int up;          // How high it is, 1000 at the top.
  int over;        // How far across, 0 on the left and 1000 on the right.
  int wide, tall;  // Squashed or stretched. 1000 is neither.
  int facing;      // 1000 with its tail on the left, -1000 on the right, and thin in between.
} Pose;

static Pose pose_at(int ms) {
  Pose pose = {0, 0, 1000, 1000, 1000};
  if (ms <= 0) return pose;
  int t = ms % HOP, side = ms / HOP % 2 ? -1 : 1, squash = 0;
  if (t < CROUCH) {
    squash = times(200, wave(t * 250 / CROUCH));
  } else if (t < CROUCH + AIR) {
    int p = (t - CROUCH) * 1000 / AIR, turn = clamp((p - 150) * 1000 / 700);
    pose.up = 4 * times(p, 1000 - p);
    pose.over = side > 0 ? p : 1000 - p;
    squash = -times(140, abs(wave(250 + p / 2)));
    pose.facing = side * wave(250 + turn / 2);
    side = 0;
  } else {
    int p = clamp((t - CROUCH - AIR) * 1000 / LAND);
    squash = times(times(280, 1000 - p), wave(250 + p));
    side = -side;
  }
  if (side) {
    pose.facing = side * 1000;
    pose.over = side > 0 ? 0 : 1000;
  }
  pose.tall = 1000 - squash;
  pose.wide = 1000 + squash * 8 / 10;
  return pose;
}

static void fill(GContext *ctx, GRect box, int round, GCornerMask corners, GColor color) {
  graphics_context_set_fill_color(ctx, color);
  graphics_fill_rect(ctx, box, round, corners);
}

// Two lines of writing, the second starting when the first is done.
static void draw_lines(GContext *ctx, GPoint left, int most, int line, int written, GColor color) {
  for (int i = 0; i < 2; i++) {
    int now = times(i ? most * 6 / 10 : most, clamp((clamp(written) - i * 500) * 2));
    if (now >= line) fill(ctx, GRect(left.x, left.y - line * 3 / 2 + i * line * 2, now, line), line / 2, GCornersAll, color);
  }
}

// What has been said so far. The newest unrolls from the edge once the bubble is out of its way.
static void draw_said(GContext *ctx, GPoint c, int bottom, int hop, int size, GColor bubble, GColor back) {
  static const uint8_t widths[] = {64, 82, 50, 70, 88, 58};  // Hundredths of ACROSS.
  if (hop < 0) return;
  int last = hop / HOP, since = hop % HOP - CROUCH, moved = since < 0 ? 0 : slowing(since * 1000 / AIR);
  for (int i = last; i >= 0 && i >= last - SAID; i--) {
    if (i == last && since < 0) continue;
    bool mine = i % 2;
    int here = i == last ? slowing((since - AIR * 4 / 10) * 1000 / AIR) : 1000;
    int w = ACROSS * widths[i % ARRAY_LENGTH(widths)] / 100, h = BODY(SIZE);
    int shown = times(size, i == last ? here : i == last - SAID ? 1000 - moved : 1000);  // The oldest makes room.
    int y = bottom - (last - i) * SLOT - times(SLOT, moved), line = times(3, SIZE);
    GColor paper = mine ? bubble : theirs(bubble, back);
    w = times(w, shown);
    h = times(h, shown);
    if (w < 8 || h < 8) continue;
    GRect box = GRect(mine ? c.x + ACROSS / 2 - w : c.x - ACROSS / 2, y - h, w, h);
    GCornerMask corners = GCornersAll & ~(mine ? GCornerBottomRight : GCornerBottomLeft);
    fill(ctx, box, h * 4 / 10, corners, outlined(mine) ? bubble : paper);
    if (outlined(mine)) fill(ctx, grect_inset(box, GEdgeInsets(2)), h * 4 / 10 - 2, corners, paper);
    if (shown > 850) draw_lines(ctx, GPoint(box.origin.x + 10, y - h / 2), w - 20, line, 1000, ink_on(paper, back, bubble));
  }
}

static void draw_bubble(GContext *ctx, GPoint tip, int across, int down, int side, int round, int more, GColor color) {
  int w = times(34, across), h = BODY(down), tail = times(7, down), bottom = tip.y - times(6, down);
  if (w < 4) w = 4;
  if (round > w / 2) round = w / 2;
  if (round > h / 2) round = h / 2;
  fill(ctx, GRect(tip.x - w / 2 - more, bottom - h - more, w + 2 * more, h + 2 * more), round + more, GCornersAll, color);
  int from = times(10, across) + more, to = times(2, across) - more;
  for (int i = 0; i < tail + (more < 0 ? 2 * more : 0); i++) {
    int end = to + times(8, across) * i / tail;
    fill(ctx, GRect(side > 0 ? tip.x - from : tip.x + end, bottom - 1 + i, from - end + 1, 1), 0, GCornerNone, color);
  }
}

void draw_wait(GContext *ctx, GPoint c, GColor bubble, GColor back, int ms, int rest, bool busy) {
  rest = clamp(rest);
  int loose = 1000 - rest, size = fx_mix(SIZE, 1000, rest), hop = ms - ENTER;
  if (ms < ENTER && busy) {
    int left = 1000 - ms * 1000 / ENTER;  // Springs up out of nothing, a little too far.
    size = times(size, 1000 - (27 * times(times(left, left), left) - 17 * times(left, left)) / 10);
    if (size < 80) return;
  }
  // The conversation is as tall as its three rows and the bubble's own, around the middle.
  int bottom = c.y + SLOT * 2 - (SLOT - BODY(SIZE)) / 2 - FIT(8, 6, 4);
  draw_said(ctx, c, bottom, hop, busy ? 1000 : clamp(1000 - 4 * rest), bubble, back);

  Pose pose = pose_at(hop);
  int aside = (ACROSS - times(34, SIZE)) / 2;
  int side = pose.facing < 0 ? -1 : 1;
  pose.facing = fx_mix(pose.facing, 1000, rest);
  // The tail's tip is what it stands on. At rest this is the same bubble as the icon.
  GPoint tip = GPoint(c.x + times(fx_mix(-aside, aside, pose.over), loose),
                      fx_mix(bottom + times(6, SIZE), c.y + 16, rest) - times(times(JUMP, pose.up), loose));
  int across = times(times(size, fx_mix(pose.wide, 1000, rest)), abs(pose.facing)), down = times(size, fx_mix(pose.tall, 1000, rest));
  if (!busy) side = pose.facing < 0 ? -1 : 1;
  if (busy && pose.up) draw_bubble(ctx, tip, across, down, side, times(9, size), 3, back);  // Stands out from what it passes.
  GColor paper = busy && side > 0 ? theirs(bubble, back) : bubble;
  bool line = busy && outlined(side < 0);
  draw_bubble(ctx, tip, across, down, side, times(9, size), 0, line ? bubble : paper);
  if (line && across > times(300, size)) draw_bubble(ctx, tip, across, down, side, times(9, size), -2, paper);
  if (!busy || across < times(400, size)) return;

  int middle = tip.y - times(6, down) - BODY(down) / 2;
  if (side > 0) {
    graphics_context_set_fill_color(ctx, ink_on(paper, back, bubble));
    for (int i = -1; i <= 1; i++) {
      int lift = wave(((ms - (i + 1) * 130) % 780 + 780) % 780 * 1000 / 780), r = FIT(3, 3, 2);
      graphics_fill_circle(ctx, GPoint(tip.x + times(i * 9, across), middle + 1 - (lift > 0 ? times(times(5, size), lift) : 0)), r);
    }
    return;
  }
  // The reply writes itself once it has turned round, and stays written until it has turned back.
  int most = times(20, across), written = hop / HOP % 2 ? 1000 : (hop % HOP - CROUCH - AIR) * 1000 / LAND;
  draw_lines(ctx, GPoint(tip.x - most / 2, middle), most, times(3, size), written, back);
}

// A layer of its own for screens with nothing else to show yet. It only runs while it's shown.
typedef struct {
  AppTimer *timer;
  int since, cost;
} Wait;

static void tick(void *context) {
  Layer *layer = context;
  Wait *wait = layer_get_data(layer);
  wait->timer = app_timer_register(FX_FRAME_MS(wait->cost), tick, layer);
  layer_mark_dirty(layer);
}

static void draw_layer(Layer *layer, GContext *ctx) {
  GRect b = layer_get_bounds(layer);
  Wait *wait = layer_get_data(layer);
  int now = fx_clock();
  draw_wait(ctx, grect_center_point(&b), ACCENT, g_look.back, now - wait->since, 0, true);
  wait->cost = (fx_clock() - now) * FX_SLOW;
}

Layer *wait_layer_create(GRect frame) {
  Layer *layer = layer_create_with_data(frame, sizeof(Wait));
  memset(layer_get_data(layer), 0, sizeof(Wait));
  layer_set_update_proc(layer, draw_layer);
  layer_set_hidden(layer, true);
  return layer;
}

void wait_layer_show(Layer *layer, bool shown) {
  Wait *wait = layer_get_data(layer);
  layer_set_hidden(layer, !shown);
  if (shown == (wait->timer != NULL)) return;
  if (shown) {
    wait->since = fx_clock();
    tick(layer);
  } else {
    app_timer_cancel(wait->timer);
    wait->timer = NULL;
  }
}

void wait_layer_destroy(Layer *layer) {
  wait_layer_show(layer, false);
  layer_destroy(layer);
}
