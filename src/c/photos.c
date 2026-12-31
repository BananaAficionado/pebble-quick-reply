#include "ui.h"

// Photos in messages. A message with several shows one at a time, to slide through. The watch has room for only a few, so
// each is asked for when it's about to be seen, and the one that was out of sight the longest makes room.
#define KEPT FIT(6, 6, 3)
#define ROOM 14000  // Bytes to have free before unpacking one, so that enough is left for everything else.
#define SPAN (PHOTO_W + 12)  // From one photo to the next.
#define DOTS_HEIGHT 16
#define MOST_DOTS 8

static struct {
  int number;
  GBitmap *bitmap;
  int seen;  // The last frame that had it.
} s_kept[KEPT];
static int s_frame;

static struct {
  int number;
  enum { Free, Wanted, Asked, Missing } state;
} s_asked[8];
static int s_next_asked;
static AppTimer *s_ask_timer;

// What was learnt about each message with photos, by the number of its first one.
typedef struct {
  int first;
  int at;       // Which one is showing.
  GSize size;   // Of a photo on its own, so that the words keep their place once it has made room for another.
} Shown;
static Shown s_shown[MAX_ROWS + 1];
static int s_next_shown;

static Fx s_slide;
static int s_moving, s_dx, s_from;  // Which message's photos are sliding, and how far they are from their place.
static void (*s_changed)(void);

void photos_init(void (*changed)(void)) { s_changed = changed; }

// What the phone sends is the first one's number and how many there are, such as "12/3".
int photos_count(const char *cell) {
  const char *count = strchr(cell, '/');
  return count ? atoi(count + 1) : 0;
}

static Shown *shown(const char *cell) {
  int first = atoi(cell);
  for (unsigned i = 0; i < ARRAY_LENGTH(s_shown); i++) {
    if (s_shown[i].first == first) return &s_shown[i];
  }
  Shown *new = &s_shown[s_next_shown];
  s_next_shown = (s_next_shown + 1) % ARRAY_LENGTH(s_shown);
  *new = (Shown){.first = first};
  return new;
}

static int find(int number) {
  for (int i = 0; i < KEPT; i++) {
    if (s_kept[i].bitmap && s_kept[i].number == number) return i;
  }
  return -1;
}

static void drop(int i) {
  if (s_kept[i].bitmap) gbitmap_destroy(s_kept[i].bitmap);
  s_kept[i].bitmap = NULL;
}

void photos_clear(void) {
  for (int i = 0; i < KEPT; i++) drop(i);
  memset(s_asked, 0, sizeof(s_asked));
}

static int asked(int number) {
  for (unsigned i = 0; i < ARRAY_LENGTH(s_asked); i++) {
    if (s_asked[i].state != Free && s_asked[i].number == number) return i;
  }
  return -1;
}

static void ask(void *unused) {
  s_ask_timer = NULL;
  for (unsigned i = 0; i < ARRAY_LENGTH(s_asked); i++) {
    if (s_asked[i].state != Wanted) continue;
    char number[12];
    snprintf(number, sizeof(number), "%d", s_asked[i].number);
    if (comm_request("photo", g_chat.id, number)) {
      s_asked[i].state = Asked;
    } else {
      s_ask_timer = app_timer_register(300, ask, NULL);
      return;
    }
  }
}

// Notes that one is in sight, or about to be, and has it fetched if it isn't here. Called while drawing, so asking comes after.
static void want(int number) {
  int i = find(number);
  if (i >= 0) {
    s_kept[i].seen = s_frame;
    return;
  }
  if (asked(number) >= 0) return;
  s_asked[s_next_asked].number = number;
  s_asked[s_next_asked].state = Wanted;
  s_next_asked = (s_next_asked + 1) % ARRAY_LENGTH(s_asked);
  if (!s_ask_timer) s_ask_timer = app_timer_register(1, ask, NULL);
}

void photos_missing(int number) {
  for (unsigned i = 0; i < ARRAY_LENGTH(s_asked); i++) {
    if (s_asked[i].state == Asked && (!number || s_asked[i].number == number)) s_asked[i].state = Missing;
  }
  s_changed();
}

// The photo that was out of sight the longest, or -1. Swapping those in sight would never end.
static int oldest(void) {
  int oldest = -1;
  for (int i = 0; i < KEPT; i++) {
    if (s_kept[i].bitmap && s_kept[i].seen != s_frame && (oldest < 0 || s_kept[i].seen < s_kept[oldest].seen)) oldest = i;
  }
  return oldest;
}

bool photos_add(int number, const uint8_t *png, size_t size) {
  int slot = find(number);
  if (slot >= 0) drop(slot);
  for (int i; heap_bytes_free() < ROOM && (i = oldest()) >= 0;) drop(i);
  slot = -1;
  for (int i = 0; slot < 0 && i < KEPT; i++) {
    if (!s_kept[i].bitmap) slot = i;
  }
  if (slot < 0) slot = oldest();
  if (slot < 0) {
    photos_missing(number);
    return false;
  }
  drop(slot);
  GBitmap *bitmap = gbitmap_create_from_png_data(png, size);
  if (!bitmap) {  // Most likely no room. The words are still there.
    photos_missing(number);
    return false;
  }
  s_kept[slot].number = number;
  s_kept[slot].bitmap = bitmap;
  s_kept[slot].seen = s_frame;
  int i = asked(number);
  if (i >= 0) s_asked[i].state = Free;
  return true;
}

void photos_frame(void) { s_frame++; }

GSize photos_size(const char *cell) {
  int count = photos_count(cell);
  if (!count) return GSizeZero;
  // Always the same for several, so that nothing jumps from one to the next.
  if (count > 1) return GSize(PHOTO_W, PHOTO_H + DOTS_HEIGHT);
  Shown *s = shown(cell);
  int i = find(s->first);
  if (i >= 0) s->size = gbitmap_get_bounds(s_kept[i].bitmap).size;
  return s->size;
}

// One photo in the middle of `box`, moved by `dx` and cut off at the sides.
static void draw_one(GContext *ctx, GBitmap *bitmap, GRect box, int dx) {
  GRect whole = gbitmap_get_bounds(bitmap);
  GRect at = GRect(box.origin.x + (box.size.w - whole.size.w) / 2 + dx, box.origin.y + (box.size.h - whole.size.h) / 2,
                   whole.size.w, whole.size.h);
  GRect in = at;
  grect_clip(&in, &box);
  if (grect_is_empty(&in)) return;
  gbitmap_set_bounds(bitmap, GRect(whole.origin.x + in.origin.x - at.origin.x, whole.origin.y + in.origin.y - at.origin.y,
                                   in.size.w, in.size.h));
  graphics_draw_bitmap_in_rect(ctx, bitmap, in);
  gbitmap_set_bounds(bitmap, whole);
}

static void draw_dots(GContext *ctx, GRect box, int at, int count) {
  if (count > MOST_DOTS) {
    char text[28];
    snprintf(text, sizeof(text), "%d of %d", at + 1, count);
    graphics_context_set_text_color(ctx, g_look.dim);
    graphics_draw_text(ctx, text, fonts_get_system_font(FONT_KEY_GOTHIC_14), GRect(box.origin.x, box.origin.y - 1, box.size.w, 16),
                       GTextOverflowModeTrailingEllipsis, GTextAlignmentCenter, NULL);
    return;
  }
  GPoint c = GPoint(box.origin.x + box.size.w / 2 - (count - 1) * 5, box.origin.y + 10);
  for (int i = 0; i < count; i++, c.x += 10) {
    graphics_context_set_fill_color(ctx, i == at ? g_look.fore : g_look.bubble);
    graphics_fill_circle(ctx, c, i == at ? 3 : 2);
  }
}

void photos_draw(GContext *ctx, GRect box, const char *cell, bool in_sight, bool ahead) {
  int count = photos_count(cell);
  if (!count) return;
  Shown *s = shown(cell);
  if (in_sight) {
    want(s->first + s->at);
    if (ahead && s->at + 1 < count) want(s->first + s->at + 1);
  }
  if (count == 1) {
    int i = find(s->first);
    if (i >= 0) draw_one(ctx, s_kept[i].bitmap, box, 0);
    return;
  }
  GRect frame = GRect(box.origin.x, box.origin.y, PHOTO_W, PHOTO_H);
  int dx = s_moving == s->first ? s_dx : 0;
  for (int n = s->at - 1; n <= s->at + 1; n++) {
    int x = dx + (n - s->at) * SPAN;
    if (n < 0 || n >= count || abs(x) >= PHOTO_W) continue;
    int i = find(s->first + n);
    if (i >= 0) {
      draw_one(ctx, s_kept[i].bitmap, frame, x);
    } else if (!x) {
      int a = asked(s->first + n);
      graphics_context_set_text_color(ctx, g_look.dim);
      graphics_draw_text(ctx, a >= 0 && s_asked[a].state == Missing ? "Couldn't load it" : "Loading...", fonts_get_system_font(FONT_SMALL),
                         GRect(frame.origin.x, frame.origin.y + PHOTO_H / 2 - 14, PHOTO_W, 24), GTextOverflowModeTrailingEllipsis,
                         GTextAlignmentCenter, NULL);
    }
  }
  draw_dots(ctx, GRect(frame.origin.x, frame.origin.y + PHOTO_H, PHOTO_W, DOTS_HEIGHT), s->at, count);
}

static void on_slide(int p) {
  s_dx = fx_mix(s_from, 0, p);
  s_changed();
}

// Goes `by` photos on from wherever they've been moved to, and slides the rest of the way.
static void settle(Shown *s, int by) {
  s->at += by;
  s_from = s_dx + by * SPAN;
  fx_start(&s_slide, 220, EaseOut, on_slide, NULL);
}

static bool can_step(const char *cell, int by) {
  int to = shown(cell)->at + by;
  return photos_count(cell) > 1 && to >= 0 && to < photos_count(cell);
}

static void take(const char *cell) {
  int first = atoi(cell);
  if (s_moving != first) s_dx = 0;
  s_moving = first;
}

bool photos_step(const char *cell, int by) {
  if (photos_count(cell) < 2) return false;
  // A held button waits for each one, rather than going on to scroll.
  if (s_slide.animation && s_moving == atoi(cell) && abs(s_dx) > SPAN / 3) return true;
  if (!can_step(cell, by)) return false;
  take(cell);
  if (!s_slide.animation) s_dx = 0;
  settle(shown(cell), by);
  return true;
}

void photos_drag(const char *cell, int dx) {
  fx_stop(&s_slide);
  take(cell);
  if (!can_step(cell, dx < 0 ? 1 : -1)) dx /= 4;  // There's nothing that way.
  s_dx = dx > PHOTO_W ? PHOTO_W : dx < -PHOTO_W ? -PHOTO_W : dx;
  s_changed();
}

void photos_let_go(const char *cell, int dx, int speed) {
  photos_drag(cell, dx);
  int by = dx < 0 ? 1 : -1;
  bool far = abs(dx) > PHOTO_W / 3, flicked = abs(speed) > 200 && (speed < 0) == (dx < 0);
  settle(shown(cell), (far || flicked) && can_step(cell, by) ? by : 0);
}

// What a photo shows, or who sent it, and the photo itself if there's one to see.

GSize note_words(const char *note, int width) {
  return graphics_text_layout_get_content_size(note, fonts_get_system_font(FONT_SMALL), GRect(0, 0, width - 2 * NOTE_PAD, 2000),
                                               GTextOverflowModeWordWrap, GTextAlignmentLeft);
}

int note_height(const char *note, const char *photos, int width) {
  int height = photos_size(photos).h;
  return note_words(note, width).h + 10 + (height ? height + NOTE_PAD : 0);
}

GRect note_photos(GRect box, const char *photos) {
  GSize size = photos_size(photos);
  return GRect(box.origin.x + (box.size.w - size.w) / 2, box.origin.y + box.size.h - NOTE_PAD - size.h, size.w, size.h);
}

void draw_note(GContext *ctx, GRect box, const char *note, const char *photos, GColor outline, GTextAlignment align, bool in_sight, bool ahead) {
  graphics_context_set_fill_color(ctx, outline);
  graphics_fill_rect(ctx, box, 8, GCornersAll);
  graphics_context_set_fill_color(ctx, g_look.back);
  graphics_fill_rect(ctx, grect_inset(box, GEdgeInsets(2)), 6, GCornersAll);
  graphics_context_set_text_color(ctx, g_look.dim);
  graphics_draw_text(ctx, note, fonts_get_system_font(FONT_SMALL), GRect(box.origin.x + NOTE_PAD, box.origin.y + 1, box.size.w - 2 * NOTE_PAD + 2, box.size.h),
                     GTextOverflowModeWordWrap, align, NULL);
  photos_draw(ctx, note_photos(box, photos), photos, in_sight, ahead);
}
