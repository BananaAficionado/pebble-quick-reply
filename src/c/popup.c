#include "ui.h"
#include "touch.h"

// Laid out like the watch's own notifications: a coloured top with an icon, then who and what.
#define BANNER FIT(74, 56, 42)
#define SIDE FIT(34, 12, 8)
// Keeps the words clear of the arrow.
#define RIGHT FIT(34, 22, 20)
#define NAME_HEIGHT FIT(34, 34, 28)
#define FROM_HEIGHT FIT(20, 20, 16)
// For one that somebody has touched, in case they then forget it.
#define IDLE_MS (3 * 60 * 1000)
#define KEY_READ 5

static Window *s_window;
static ScrollLayer *s_scroll;
static Layer *s_content, *s_hint;
static Table s_message;
static char *s_current;
// Messages under the one showing, the next one first.
#define MAX_WAITING 5
static char *s_waiting[MAX_WAITING];
static int s_waiting_count;
static char s_error[100];
static Fx s_error_fx;
static int s_error_in;  // Red spreads from the middle, 0 to 1000.
static AppTimer *s_timeout;
static bool s_notice;  // Only says who wrote, until somebody asks to see it.
static bool s_touched, s_read;  // What was done with the message showing.
static bool s_in_chat;  // The whole chat is open on top, as more than one message in it is unread.
static AppTimer *s_leave_timer;

// The colour covers the screen while waiting (0) and snaps up into the banner (1000).
static Fx s_open_fx;
static int s_open;
static int s_body_height;
static GRect s_note;  // Where the photos and what's said about them go, with no height if there are none.
// Both are measured once: too slow to do for every frame.
static char *s_next;  // Shown once the colour has covered the last message.
static AppTimer *s_wait_timer;
static int s_since, s_waited, s_cost;  // When it started waiting, for how long, and what a frame takes to draw.

static void exit_unread(void *unused) {
  s_timeout = NULL;
  popup_close(false);
}

static void close_in(int ms) {
  if (s_timeout) app_timer_cancel(s_timeout);
  s_timeout = ms ? app_timer_register(ms, exit_unread, NULL) : NULL;
}

void popup_hold(void) {
  if (s_timeout) app_timer_cancel(s_timeout);
  s_timeout = NULL;
}

void popup_touched(void) {
  if (!s_window) return;
  if (!s_message.count || s_next) return;
  s_touched = true;
  close_in(g_look.closes ? IDLE_MS : 0);
  if (s_notice || s_read) return;
  s_read = true;
  comm_request("read", g_chat.id, NULL);
}

const char *popup_last_read(void) {
  static char id[ID_SIZE];
  if (persist_exists(KEY_READ)) persist_read_string(KEY_READ, id, sizeof(id));
  persist_delete(KEY_READ);
  return id;
}

void popup_close(bool replied) {
  s_in_chat = false;
  // Closing leaves no time to tell the phone, so that's done when the app next opens.
  if (s_read) persist_write_string(KEY_READ, g_chat.id);
  // Goes back to the watchface rather than the app menu, as a notification would.
  exit_reason_set(APP_EXIT_ACTION_PERFORMED_SUCCESSFULLY);
  window_stack_pop_all(replied);
}

static char *copy(const char *text) {
  char *out = malloc(strlen(text) + 1);
  if (out) strcpy(out, text);
  return out;
}

static void add_waiting(const char *data, bool on_top) {
  char *added = copy(data);
  if (!added) return;
  if (s_waiting_count == MAX_WAITING) free(s_waiting[--s_waiting_count]);
  if (on_top) {
    memmove(&s_waiting[1], &s_waiting[0], s_waiting_count * sizeof(char *));
    s_waiting[0] = added;
  } else {
    s_waiting[s_waiting_count] = added;
  }
  s_waiting_count++;
}

static bool from_chat(const char *data, const char *id) {
  size_t length = strlen(id);
  return !strncmp(data, id, length) && data[length] == '\x1f';
}

// For when its whole chat is shown instead.
static void drop_waiting(const char *id) {
  int kept = 0;
  for (int i = 0; i < s_waiting_count; i++) {
    if (from_chat(s_waiting[i], id)) free(s_waiting[i]);
    else s_waiting[kept++] = s_waiting[i];
  }
  s_waiting_count = kept;
}

static GFont name_font(void) { return fonts_get_system_font(FONT_NAME); }
static GFont body_font(void) { return fonts_get_system_font(FONT_BODY); }

static int text_height(const char *text, GFont font, int width) {
  return graphics_text_layout_get_content_size(text, font, GRect(0, 0, width, 2000),
                                               GTextOverflowModeWordWrap, TEXT_ALIGN).h;
}

static void draw_mail(GContext *ctx, GPoint c, GColor behind) {
  graphics_context_set_fill_color(ctx, legible_on(behind));
  graphics_fill_rect(ctx, GRect(c.x - 17, c.y - 11, 34, 23), 3, GCornersAll);
  graphics_context_set_stroke_color(ctx, behind);
  graphics_context_set_stroke_width(ctx, 3);
  graphics_draw_line(ctx, GPoint(c.x - 15, c.y - 8), GPoint(c.x, c.y + 3));
  graphics_draw_line(ctx, GPoint(c.x + 15, c.y - 8), GPoint(c.x, c.y + 3));
}

// The colour from the top down to `height`, its lower edge bowed by `bulge` as if stretched.
static void draw_flood(GContext *ctx, int width, int height, int bulge, GColor color) {
  graphics_context_set_fill_color(ctx, color);
  if (height > 0) graphics_fill_rect(ctx, GRect(0, 0, width, height), 0, GCornerNone);
  graphics_context_set_stroke_width(ctx, 1);
  graphics_context_set_stroke_color(ctx, bulge > 0 ? color : g_look.back);
  for (int x = 0; bulge && x < width; x++) {
    int from_middle = 2 * x - width;
    int depth = bulge - bulge * from_middle / width * from_middle / width;
    if (depth) graphics_draw_line(ctx, GPoint(x, height), GPoint(x, height + depth));
  }
}

static void draw_content(Layer *layer, GContext *ctx) {
  GRect b = layer_get_bounds(layer);
  int screen = layer_get_bounds(window_get_root_layer(s_window)).size.h;
  int width = b.size.w - SIDE - RIGHT;
  bool loaded = s_message.count > 0;
  const char **m = s_message.cell[0];
  GColor color = loaded ? service_color(m[1]) : ACCENT;

  if (loaded && s_open > 0) {
    // The words ride up behind the edge of the colour.
    int y = BANNER + 2 + fx_mix(150, 0, s_open);
    graphics_context_set_text_color(ctx, g_look.fore);
    graphics_draw_text(ctx, m[2], name_font(), GRect(SIDE - FIT(10, 0, 0), y, width + FIT(20, 0, 0), NAME_HEIGHT),
                       GTextOverflowModeTrailingEllipsis, TEXT_ALIGN, NULL);
    y += NAME_HEIGHT + fx_mix(30, 0, s_open);
    draw_app(ctx, m[1], m[4], g_look.style, fonts_get_system_font(FONT_SMALL), GRect(SIDE, y, width, 22), TEXT_ALIGN, g_look.dim, color);
    y += FROM_HEIGHT + fx_mix(30, 0, s_open);
    if (s_note.size.h) {
      y += 6;
      photos_frame();
      draw_note(ctx, GRect(SIDE, y, width, s_note.size.h), m[7], m[10], g_look.bubble, TEXT_ALIGN, true, true);
      y += s_note.size.h;
    }
    graphics_context_set_text_color(ctx, g_look.fore);
    int h = s_body_height;
    graphics_draw_text(ctx, m[s_notice ? 9 : 3], body_font(), GRect(SIDE, y, width, h + 8), GTextOverflowModeWordWrap,
                       TEXT_ALIGN, NULL);
  }

  int height = fx_mix(screen, BANNER, s_open), now = fx_clock();
  draw_flood(ctx, b.size.w, height, fx_mix(44, 0, s_open), color);
  if (s_error[0] && !loaded) {
    graphics_context_set_fill_color(ctx, g_look.bad);
    graphics_fill_circle(ctx, GPoint(b.size.w / 2, screen / 2), fx_mix(0, screen * 3 / 4, s_error_in));
    if (s_error_in < 500) return;
    graphics_context_set_text_color(ctx, g_look.on_bad);
    graphics_draw_text(ctx, s_error, body_font(), GRect(EDGE, screen * 3 / 10, b.size.w - 2 * EDGE, screen / 2), GTextOverflowModeWordWrap,
                       GTextAlignmentCenter, NULL);
    return;
  }
  GPoint icon = GPoint(b.size.w / 2, height / 2 + 2);
  if (loaded && !strcmp(m[1], "gmail")) draw_mail(ctx, icon, color);
  else draw_wait(ctx, icon, legible_on(color), color, s_waited, s_open, !loaded);
  s_cost = (fx_clock() - now) * FX_SLOW;
}

static void draw_popup_hint(Layer *layer, GContext *ctx) {
  draw_hint(ctx, layer_get_bounds(layer), ACCENT, g_look.on_accent, fx_mix(40, 0, s_open));
}

static void on_open_step(int p) {
  s_open = p;
  layer_mark_dirty(s_content);
  layer_mark_dirty(s_hint);
}

static void on_close_step(int p) { on_open_step(1000 - p); }

static void on_error_step(int p) {
  s_error_in = p;
  layer_mark_dirty(s_content);
}

static void next_frame(void *unused) {
  s_wait_timer = NULL;
  if (s_message.count || s_error[0]) return;
  s_waited = fx_clock() - s_since;
  layer_mark_dirty(s_content);
  s_wait_timer = app_timer_register(FX_FRAME_MS(s_cost), next_frame, NULL);
}

// The bubble has landed as the icon. From now on it only grows and shrinks with the colour.
static void on_opened(void) { s_waited = 0; }

static void open_reply(void);

static bool on_sideways(GPoint from, int dx, bool done, int speed) {
  from.y -= scroll_layer_get_content_offset(s_scroll).y;
  if (!s_note.size.h || !grect_contains_point(&s_note, &from)) return false;
  if (done) photos_let_go(s_message.cell[0][10], dx, speed);
  else photos_drag(s_message.cell[0][10], dx);
  return true;
}

static void go_back(void) {
  if (s_next) return;
  popup_touched();
  if (!popup_next()) popup_close(false);
}

static void on_swipe(bool right) {
  if (right) go_back();
  else open_reply();
}

static void take_swipes(void) {
  bool several = s_message.count && s_note.size.h && photos_count(s_message.cell[0][10]) > 1;
  swipes_take(several, s_scroll, on_sideways, on_swipe);
}

// Makes room for the words of the message showing.
static void measure(void) {
  GRect bounds = layer_get_bounds(window_get_root_layer(s_window));
  const char *note = s_message.cell[0][7];
  int width = bounds.size.w - SIDE - RIGHT;
  s_note = GRect(SIDE, BANNER + 2 + NAME_HEIGHT + FROM_HEIGHT + 6, width,
                 note[0] && !s_notice ? note_height(note, s_message.cell[0][10], width) : 0);
  s_body_height = text_height(s_message.cell[0][s_notice ? 9 : 3], body_font(), width);
  int height = BANNER + 2 + NAME_HEIGHT + FROM_HEIGHT + s_note.size.h + 6 + s_body_height + FIT(60, 20, 18);
  if (height < bounds.size.h) height = bounds.size.h;
  layer_set_frame(s_content, GRect(0, 0, bounds.size.w, height));
  scroll_layer_set_content_size(s_scroll, GSize(bounds.size.w, height));
  if (window_stack_get_top_window() == s_window) take_swipes();
}

static void open_chat(void) {
  s_in_chat = true;
  chat_window_push();
}

static void reveal(const char *data) {
  table_parse(&s_message, data);
  if (!s_message.count) return;
  free(s_current);
  s_current = copy(data);
  const char **m = s_message.cell[0];
  snprintf(g_chat.id, sizeof(g_chat.id), "%s", m[0]);
  snprintf(g_chat.name, sizeof(g_chat.name), "%s", m[2]);
  snprintf(g_chat.service, sizeof(g_chat.service), "%s", m[1]);
  g_chat.can_reply = m[5][0] == '1';
  g_chat.unread = atoi(m[8]);
  s_notice = m[9][0];
  s_touched = s_read = false;
  bool whole_chat = g_chat.unread > 1;
  look_for(g_chat.service);
  if (!whole_chat) {  // Or else the chat asks for them as it opens.
    table_free(&g_suggestions);
    g_suggesting = g_chat.can_reply;
    if (g_chat.can_reply) comm_request("suggest", g_chat.id, NULL);
  }

  measure();
  scroll_layer_set_content_offset(s_scroll, GPointZero, false);
  layer_set_hidden(s_hint, !g_chat.can_reply && !s_notice);
  if (whole_chat && !s_notice) {
    s_open = 0;
    open_chat();
  } else {
    fx_start(&s_open_fx, 520, EaseOutBack, on_open_step, on_opened);
  }
  close_in(g_look.closes * 1000);
  if (!quiet_time_is_active()) {
    vibes_double_pulse();
    light_enable_interaction();
  }
}

static void on_covered(void) {
  char *data = s_next;
  s_next = NULL;
  if (data) reveal(data);
  free(data);
}

static void show(const char *data) {
  if (!s_message.count || !s_open) {  // Under a chat, the colour already covers the screen.
    reveal(data);
    return;
  }
  free(s_next);
  s_next = copy(data);
  if (!s_next) return;
  scroll_layer_set_content_offset(s_scroll, GPointZero, true);
  fx_start(&s_open_fx, 220, EaseIn, on_close_step, on_covered);
}

void popup_window_message(const char *data, const char *error) {
  if (!s_window) return;
  if (error) {
    // Once a message is showing, losing touch with the server isn't worth interrupting for.
    if (s_message.count) return;
    snprintf(s_error, sizeof(s_error), "%s", error);
    fx_start(&s_error_fx, 350, EaseOut, on_error_step, NULL);
    if (!quiet_time_is_active()) vibes_short_pulse();
    close_in(g_look.closes ? g_look.closes * 1000 : IDLE_MS);
  } else if (!data[0]) {
    // Whatever opened us wasn't a message we can show.
    if (!s_message.count) popup_close(false);
  } else {
    static Table row;
    table_parse(&row, data);
    bool older = row.count && row.cell[0][6][0] == '1';
    bool same = row.count && s_message.count && !strcmp(row.cell[0][0], g_chat.id);
    int unread = row.count ? atoi(row.cell[0][8]) : 0;
    if (unread > 1) drop_waiting(row.cell[0][0]);
    table_free(&row);
    bool at_popup = window_stack_get_top_window() == s_window && !s_next;
    bool at_chat = s_in_chat && chat_window_shows(g_chat.id) && chat_window_on_top();
    if (at_chat && same) {
      // It joins the others on the screen.
      char *added = copy(data);
      if (!added) return;
      free(s_current);
      s_current = added;
      g_chat.unread = unread;
      s_read = false;
      chat_window_refresh();
      if (!s_touched) close_in(g_look.closes * 1000);
      if (!quiet_time_is_active()) vibes_short_pulse();
    } else if (older) {
      add_waiting(data, false);
    } else if (at_popup || (at_chat && !s_touched)) {
      if (s_current && !(same && unread > 1)) add_waiting(s_current, true);
      popup_end_chat();
      show(data);
    } else {
      // Someone is writing a reply: don't change what they're looking at.
      add_waiting(data, true);
      if (!quiet_time_is_active()) vibes_short_pulse();
    }
  }
}

// Replaces one kept message with `data` if they have the same number, which is the last field.
static bool replace(char **kept, const char *data) {
  const char *number = strrchr(data, '\x1f');
  const char *other = *kept ? strrchr(*kept, '\x1f') : NULL;
  if (!number || !other || strcmp(number, other)) return false;
  char *changed = copy(data);
  if (!changed) return false;
  free(*kept);
  *kept = changed;
  return true;
}

void popup_window_described(const char *data) {
  if (!s_window) return;
  for (int i = 0; i < s_waiting_count; i++) replace(&s_waiting[i], data);
  replace(&s_next, data);
  if (!s_message.count || !replace(&s_current, data)) return;
  table_parse(&s_message, data);
  if (!s_message.count) return;
  measure();
  layer_mark_dirty(s_content);
}

void popup_window_thumb(void) {
  if (!s_window || !s_message.count) return;
  measure();
  layer_mark_dirty(s_content);
}

void popup_window_photos(void) {
  if (s_window) layer_mark_dirty(s_content);
}

bool popup_waiting(void) { return s_waiting_count > 0; }

void popup_end_chat(void) {
  s_in_chat = false;
  chat_window_remove();
}

bool popup_next(void) {
  if (!s_waiting_count) return false;
  popup_end_chat();
  char *data = s_waiting[0];
  memmove(&s_waiting[0], &s_waiting[1], --s_waiting_count * sizeof(char *));
  show(data);
  free(data);
  return true;
}

// So that it's still open if it comes back after another one.
static void drop_notice(char *data) {
  for (int i = 0; i < 9 && data; i++) {
    data = strchr(data, '\x1f');
    if (data) data++;
  }
  char *end = data ? strchr(data, '\x1f') : NULL;
  if (end) memmove(data, end, strlen(end) + 1);
}

// From saying who wrote to showing what.
static void open_message(void) {
  s_notice = false;
  if (s_current) drop_notice(s_current);
  measure();
  layer_set_hidden(s_hint, !g_chat.can_reply);
  layer_mark_dirty(s_content);
  if (g_chat.unread > 1) open_chat();
}

static void open_reply(void) {
  if (!s_message.count || s_next) return;
  if (s_notice) {
    open_message();
    popup_touched();
  } else if (g_chat.can_reply) {
    popup_touched();
    popup_hold();
    reply_window_push();
  }
}

void popup_leave_chat(void) {
  if (!s_window) return;
  popup_touched();
  if (!popup_next()) popup_close(false);
}

static void leave(void *unused) {
  s_leave_timer = NULL;
  popup_leave_chat();
}

static void on_select(ClickRecognizerRef recognizer, void *context) {
  popup_touched();
  open_reply();
}

static void on_button(ClickRecognizerRef recognizer, void *context) { popup_touched(); }

static void on_back(ClickRecognizerRef recognizer, void *context) { go_back(); }

// Goes through the photos on the screen before scrolling on.
static void on_scroll(ClickRecognizerRef recognizer, void *context) {
  bool down = click_recognizer_get_button_id(recognizer) == BUTTON_ID_DOWN;
  if (s_message.count && s_note.size.h) {
    const char *photos = s_message.cell[0][10];
    GRect box = note_photos(s_note, photos);
    int top = box.origin.y + scroll_layer_get_content_offset(s_scroll).y;
    if (top >= 0 && top + box.size.h <= layer_get_bounds(scroll_layer_get_layer(s_scroll)).size.h && photos_step(photos, down ? 1 : -1)) return;
  }
  if (down) scroll_layer_scroll_down_click_handler(recognizer, s_scroll);
  else scroll_layer_scroll_up_click_handler(recognizer, s_scroll);
}

static void click_config(void *context) {
  window_single_click_subscribe(BUTTON_ID_SELECT, on_select);
  window_single_click_subscribe(BUTTON_ID_BACK, on_back);
  window_single_repeating_click_subscribe(BUTTON_ID_UP, 100, on_scroll);
  window_single_repeating_click_subscribe(BUTTON_ID_DOWN, 100, on_scroll);
  // Beside the scrolling, which has these buttons already.
  window_raw_click_subscribe(BUTTON_ID_UP, on_button, NULL, NULL);
  window_raw_click_subscribe(BUTTON_ID_DOWN, on_button, NULL, NULL);
}

static void on_tap(GPoint at) { open_reply(); }
static void appear(Window *window) {
  taps_start(on_tap, popup_touched);
  take_swipes();
  // Back from the chat by a swipe. Once this is done, as windows can't be changed from here.
  if (s_in_chat && !s_leave_timer) s_leave_timer = app_timer_register(1, leave, NULL);
}
static void disappear(Window *window) { taps_stop(); }

static void load(Window *window) {
  Layer *root = window_get_root_layer(window);
  GRect bounds = layer_get_bounds(root);
  s_scroll = scroll_layer_create(bounds);
  scroll_layer_set_shadow_hidden(s_scroll, true);
  scroll_layer_set_callbacks(s_scroll, (ScrollLayerCallbacks){.click_config_provider = click_config,
                                                              .content_offset_changed_handler = taps_scrolled});
  scroll_layer_set_click_config_onto_window(s_scroll, window);
  s_content = layer_create(bounds);
  layer_set_update_proc(s_content, draw_content);
  scroll_layer_add_child(s_scroll, s_content);
  scroll_layer_set_content_size(s_scroll, bounds.size);
  layer_add_child(root, scroll_layer_get_layer(s_scroll));
  s_hint = layer_create(HINT_FRAME(bounds));
  layer_set_update_proc(s_hint, draw_popup_hint);
  layer_set_hidden(s_hint, true);
  layer_add_child(root, s_hint);
  s_open = s_error_in = 0;
  s_notice = s_touched = s_read = s_in_chat = false;
  s_note = GRectZero;
  s_error[0] = 0;
  s_since = fx_clock();
  next_frame(NULL);
}

static void unload(Window *window) {
  if (s_timeout) app_timer_cancel(s_timeout);
  s_timeout = NULL;
  if (s_leave_timer) app_timer_cancel(s_leave_timer);
  s_leave_timer = NULL;
  if (s_wait_timer) app_timer_cancel(s_wait_timer);
  s_wait_timer = NULL;
  fx_stop(&s_open_fx);
  fx_stop(&s_error_fx);
  free(s_next);
  s_next = NULL;
  layer_destroy(s_hint);
  layer_destroy(s_content);
  scroll_layer_destroy(s_scroll);
  table_free(&s_message);
  free(s_current);
  s_current = NULL;
  while (s_waiting_count) free(s_waiting[--s_waiting_count]);
  window_destroy(window);
  s_window = NULL;
}

void popup_window_look(void) {
  if (!s_window) return;
  window_set_background_color(s_window, g_look.back);
  layer_mark_dirty(s_content);
}

void popup_window_push(void) {
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){
    .load = load, .appear = appear, .disappear = disappear, .unload = unload});
  window_set_background_color(s_window, g_look.back);
  window_stack_push(s_window, false);
}
