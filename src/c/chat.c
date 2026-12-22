#include "ui.h"
#include "touch.h"

#define BAR FIT(64, 54, 42)
#define TOP (BAR + FIT(14, 8, 6))
#define BOTTOM FIT(60, 8, 6)
#define SIDE FIT(24, 6, 4)
#define BUBBLE_MAX FIT(176, 160, 118)
#define PAD_X 10
#define GAP 6

static Window *s_window;
static ScrollLayer *s_scroll;
static Layer *s_content, *s_top, *s_hint;
static TextLayer *s_status;
static Table s_messages;
static GRect s_bubble[MAX_ROWS];
static bool s_label[MAX_ROWS];

static GFont text_font(void) { return fonts_get_system_font(FONT_BODY); }
static GFont label_font(void) { return fonts_get_system_font(FONT_SMALL); }
static bool is_me(int i) { return s_messages.cell[i][0][0] == '1'; }

static void lay_out(void) {
  int width = layer_get_bounds(window_get_root_layer(s_window)).size.w;
  int y = TOP;
  for (int i = 0; i < s_messages.count; i++) {
    const char *who = s_messages.cell[i][1];
    bool new_speaker = i == 0 || is_me(i - 1) != is_me(i) || strcmp(s_messages.cell[i - 1][1], who);
    // In a chat with one person their name is already at the top.
    s_label[i] = !is_me(i) && who[0] && new_speaker && strncmp(who, g_chat.name, strlen(who));
    if (i && new_speaker) y += 6;
    if (s_label[i]) y += 20;
    GSize size = graphics_text_layout_get_content_size(
        s_messages.cell[i][2], text_font(), GRect(0, 0, BUBBLE_MAX - 2 * PAD_X, 2000),
        GTextOverflowModeWordWrap, GTextAlignmentLeft);
    int w = size.w + 2 * PAD_X + 2;
    if (w < 40) w = 40;
    int h = size.h + 12;
    s_bubble[i] = GRect(is_me(i) ? width - SIDE - w : SIDE, y, w, h);
    y += h + GAP;
  }
  GSize content = GSize(width, y + BOTTOM);
  layer_set_frame(s_content, GRect(0, 0, content.w, content.h));
  scroll_layer_set_content_size(s_scroll, content);
}

static void draw_content(Layer *layer, GContext *ctx) {
  for (int i = 0; i < s_messages.count; i++) {
    GRect b = s_bubble[i];
    if (s_label[i]) {
      graphics_context_set_text_color(ctx, g_look.dim);
      graphics_draw_text(ctx, s_messages.cell[i][1], label_font(),
                         GRect(b.origin.x + PAD_X, b.origin.y - 22, BUBBLE_MAX - 2 * PAD_X, 20),
                         GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft, NULL);
    }
    graphics_context_set_fill_color(ctx, is_me(i) ? ACCENT : g_look.bubble);
    graphics_fill_rect(ctx, b, 12, GCornersAll);
    graphics_context_set_text_color(ctx, is_me(i) ? g_look.on_accent : g_look.fore);
    graphics_draw_text(ctx, s_messages.cell[i][2], text_font(),
                       GRect(b.origin.x + PAD_X, b.origin.y, b.size.w - 2 * PAD_X + 2, b.size.h),
                       GTextOverflowModeWordWrap, GTextAlignmentLeft, NULL);
  }
}

static void draw_top(Layer *layer, GContext *ctx) {
  GRect b = layer_get_bounds(layer);
  graphics_context_set_fill_color(ctx, g_look.back);
  graphics_fill_rect(ctx, b, 0, GCornerNone);
  graphics_context_set_text_color(ctx, g_look.fore);
  graphics_draw_text(ctx, g_chat.name, fonts_get_system_font(FONT_BODY_BOLD),
                     GRect(FIT(60, 8, 6), FIT(12, 1, 2), b.size.w - 2 * FIT(60, 8, 6), 30), GTextOverflowModeTrailingEllipsis,
                     GTextAlignmentCenter, NULL);
  graphics_context_set_text_color(ctx, g_look.dim);
  graphics_draw_text(ctx, service_name(g_chat.service), label_font(), GRect(0, FIT(37, 27, 21), b.size.w, 22),
                     GTextOverflowModeTrailingEllipsis, GTextAlignmentCenter, NULL);
  graphics_context_set_stroke_color(ctx, g_look.bubble);
  graphics_draw_line(ctx, GPoint(0, b.size.h - 1), GPoint(b.size.w, b.size.h - 1));
}

void draw_hint(GContext *ctx, GRect b, GColor circle, GColor arrow, int out) {
  int x = b.size.w + out, y = b.size.h / 2;
  graphics_context_set_fill_color(ctx, circle);
  graphics_fill_circle(ctx, GPoint(x + 6, y), 22);
  graphics_context_set_stroke_color(ctx, arrow);
  graphics_context_set_stroke_width(ctx, 3);
  graphics_draw_line(ctx, GPoint(x - 10, y - 6), GPoint(x - 4, y));
  graphics_draw_line(ctx, GPoint(x - 10, y + 6), GPoint(x - 4, y));
}

void draw_select_hint(Layer *layer, GContext *ctx) {
  draw_hint(ctx, layer_get_bounds(layer), ACCENT, g_look.on_accent, 0);
}

static void open_reply(void) {
  if (g_chat.can_reply && s_messages.count) reply_window_push();
}

static void on_select(ClickRecognizerRef recognizer, void *context) { open_reply(); }

static void click_config(void *context) {
  window_single_click_subscribe(BUTTON_ID_SELECT, on_select);
}

void chat_window_messages(const char *data, const char *error) {
  if (!s_window) return;
  if (!error) table_parse(&s_messages, data);
  bool empty = error || !s_messages.count;
  window_set_background_color(s_window, error ? ERROR_RED : g_look.back);
  text_layer_set_text_color(s_status, error ? GColorWhite : g_look.fore);
  text_layer_set_text(s_status, error ? error : "No messages");
  layer_set_hidden(text_layer_get_layer(s_status), !empty);
  layer_set_hidden(s_hint, empty || !g_chat.can_reply);
  if (empty) return;
  lay_out();
  layer_mark_dirty(s_content);
  // Opens on the newest message.
  GSize size = scroll_layer_get_content_size(s_scroll);
  scroll_layer_set_content_offset(s_scroll, GPoint(0, -size.h), false);
}

static void on_tap(GPoint at) { open_reply(); }
static void appear(Window *window) { taps_start(on_tap); }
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
  layer_add_child(root, scroll_layer_get_layer(s_scroll));
  s_top = layer_create(GRect(0, 0, bounds.size.w, BAR));
  layer_set_update_proc(s_top, draw_top);
  layer_add_child(root, s_top);
  s_hint = layer_create(HINT_FRAME(bounds));
  layer_set_update_proc(s_hint, draw_select_hint);
  layer_set_hidden(s_hint, true);
  layer_add_child(root, s_hint);
  s_status = text_layer_create(GRect(EDGE, bounds.size.h / 3, bounds.size.w - 2 * EDGE, bounds.size.h / 2));
  text_layer_set_font(s_status, fonts_get_system_font(FONT_BODY));
  text_layer_set_text_alignment(s_status, GTextAlignmentCenter);
  text_layer_set_background_color(s_status, GColorClear);
  text_layer_set_text_color(s_status, g_look.fore);
  text_layer_set_text(s_status, "Loading...");
  layer_add_child(root, text_layer_get_layer(s_status));
}

static void unload(Window *window) {
  text_layer_destroy(s_status);
  layer_destroy(s_hint);
  layer_destroy(s_top);
  layer_destroy(s_content);
  scroll_layer_destroy(s_scroll);
  table_free(&s_messages);
  window_destroy(window);
  s_window = NULL;
}

void chat_window_push(void) {
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){
    .load = load, .appear = appear, .disappear = disappear, .unload = unload});
  window_set_background_color(s_window, g_look.back);
  window_stack_push(s_window, true);
  table_free(&g_suggestions);
  g_suggesting = g_chat.can_reply;
  comm_request("messages", g_chat.id, NULL);
  // Asked for now so they are ready by the time the reply menu opens.
  if (g_chat.can_reply) comm_request("suggest", g_chat.id, NULL);
}

void chat_window_remove(void) {
  if (s_window) window_stack_remove(s_window, false);
}
