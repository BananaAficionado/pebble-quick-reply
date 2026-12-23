#include "ui.h"

// Shown until the phone has been paired with a server: the app can do nothing without one.
#define HEADING_HEIGHT FIT(64, 34, 28)

// The way to the guide, as a code for the phone's camera. Each number is a row of squares, 1 for a dark one.
// QR: HTTPS://GITHUB.COM/BANANAAFICIONADO/PEBBLE-QUICK-REPLY
#define QR_SIZE 29
static const uint32_t QR[QR_SIZE] = {
    0x1fde837f, 0x10416741, 0x1757445d, 0x17407c5d, 0x1749f15d, 0x10571041, 0x1fd5557f, 0x00071a00,
    0x146ff825, 0x05278278, 0x13f62139, 0x0b1894e2, 0x0cecadf1, 0x10823eed, 0x09e3f945, 0x16344b2d,
    0x1fccca46, 0x0b23c9d1, 0x196f234a, 0x028b8d6e, 0x1c6fb9fb, 0x00173513, 0x1fdde75b, 0x10445f17,
    0x1742e5fa, 0x1743fe8a, 0x175a42d7, 0x104f8ce9, 0x1fda5097,
};
#define SQUARE FIT(5, 5, 4)

static Window *s_window;
static ScrollLayer *s_scroll;
static Layer *s_code;
static TextLayer *s_heading, *s_steps;
static Fx s_bounce;
static int s_lift, s_bounces;

static const char STEPS[] =
    "This app needs the free Quick Reply app on your Mac or PC, or on a home server.\n\n"
    "1. Install it\n2. Pair your phone\n3. Add your accounts\n4. Make the iPhone shortcut\n\n"
    "The steps are also in the Pebble app, in Quick Reply's settings.";

// The first screenful. All white, as a camera needs an empty edge around the code.
static void draw_code(Layer *layer, GContext *ctx) {
  GRect b = layer_get_bounds(layer);
  graphics_context_set_fill_color(ctx, GColorWhite);
  graphics_fill_rect(ctx, b, 0, GCornerNone);
  graphics_context_set_text_color(ctx, GColorBlack);
  graphics_draw_text(ctx, "Scan to set up", fonts_get_system_font(FIT(FONT_KEY_GOTHIC_24_BOLD, FONT_KEY_GOTHIC_28_BOLD, FONT_KEY_GOTHIC_24_BOLD)),
                     GRect(0, FIT(20, 4, -3), b.size.w, 34), GTextOverflowModeFill, GTextAlignmentCenter, NULL);
  graphics_context_set_fill_color(ctx, GColorBlack);
  int left = (b.size.w - QR_SIZE * SQUARE) / 2, top = FIT(64, 46, 32);
  for (int y = 0; y < QR_SIZE; y++) {
    // Squares side by side are drawn as one, as this is redrawn for each frame of the arrow.
    for (int x = 0, run; x < QR_SIZE; x += run + 1) {
      for (run = 0; x + run < QR_SIZE && QR[y] >> (QR_SIZE - 1 - x - run) & 1; run++) {}
      if (run) graphics_fill_rect(ctx, GRect(left + x * SQUARE, top + y * SQUARE, run * SQUARE, SQUARE), 0, GCornerNone);
    }
  }
  // There's more underneath.
  int x = b.size.w / 2, y = b.size.h - FIT(20, 14, 7) - s_lift;
  graphics_context_set_stroke_width(ctx, 3);
  graphics_context_set_stroke_color(ctx, GColorDarkGray);
  graphics_draw_line(ctx, GPoint(x - 7, y - 4), GPoint(x, y + 3));
  graphics_draw_line(ctx, GPoint(x, y + 3), GPoint(x + 7, y - 4));
}

// The arrow hops, hops again lower, then rests.
static void bounce_step(int p) {
  int t = p < 400 ? p * 1000 / 400 : p < 650 ? (p - 400) * 1000 / 250 : 0, height = p < 400 ? FIT(10, 10, 6) : FIT(4, 4, 2);
  int lift = height * (4 * t * (1000 - t) / 1000) / 1000;
  if (lift == s_lift) return;
  s_lift = lift;
  layer_mark_dirty(s_code);
}

// About a minute of it, so a watch left on this screen doesn't run itself flat.
static void bounce(void) {
  if (++s_bounces <= 40) fx_start(&s_bounce, 1500, Linear, bounce_step, bounce);
}

// It only runs while it can be seen.
static void scrolled(ScrollLayer *scroll, void *context) {
  bool seen = scroll_layer_get_content_offset(scroll).y > -layer_get_bounds(s_code).size.h / 2;
  if (seen == !!s_bounce.animation) return;
  s_bounces = 0;
  if (seen) bounce(); else fx_stop(&s_bounce);
}

static void appear(Window *window) {
  s_bounces = 0;
  bounce();
}

static void disappear(Window *window) { fx_stop(&s_bounce); }

static void on_back(ClickRecognizerRef recognizer, void *context) { window_stack_pop_all(true); }

static void click_config(void *context) { window_single_click_subscribe(BUTTON_ID_BACK, on_back); }

static TextLayer *add_text(const char *text, const char *font, GRect frame) {
  TextLayer *layer = text_layer_create(frame);
  text_layer_set_background_color(layer, GColorClear);
  text_layer_set_text_color(layer, g_look.on_accent);
  text_layer_set_font(layer, fonts_get_system_font(font));
  text_layer_set_text_alignment(layer, TEXT_ALIGN);
  text_layer_set_text(layer, text);
  scroll_layer_add_child(s_scroll, text_layer_get_layer(layer));
  return layer;
}

static void load(Window *window) {
  Layer *root = window_get_root_layer(window);
  GRect b = layer_get_bounds(root);
  s_scroll = scroll_layer_create(b);
  scroll_layer_set_shadow_hidden(s_scroll, true);
  scroll_layer_set_callbacks(s_scroll, (ScrollLayerCallbacks){.click_config_provider = click_config, .content_offset_changed_handler = scrolled});
  scroll_layer_set_click_config_onto_window(s_scroll, window);
  int width = b.size.w - 2 * EDGE;
  int top = b.size.h;
  s_code = layer_create(b);
  layer_set_update_proc(s_code, draw_code);
  scroll_layer_add_child(s_scroll, s_code);
  s_heading = add_text("Setup needed", FONT_NAME, GRect(EDGE, top + FIT(26, 4, 2), width, 34));
  s_steps = add_text(STEPS, FONT_BODY, GRect(EDGE, top + HEADING_HEIGHT, width, 2000));
  int height = text_layer_get_content_size(s_steps).h + 10;
  text_layer_set_size(s_steps, GSize(width, height));
  scroll_layer_set_content_size(s_scroll, GSize(b.size.w, top + HEADING_HEIGHT + height + FIT(60, 12, 10)));
  layer_add_child(root, scroll_layer_get_layer(s_scroll));
}

static void unload(Window *window) {
  layer_destroy(s_code);
  text_layer_destroy(s_heading);
  text_layer_destroy(s_steps);
  scroll_layer_destroy(s_scroll);
  window_destroy(window);
  s_window = NULL;
}

void setup_window_push(void) {
  if (s_window) return;
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){.load = load, .appear = appear, .disappear = disappear, .unload = unload});
  window_set_background_color(s_window, ACCENT);
  window_stack_push(s_window, true);
}

void setup_window_remove(void) {
  if (s_window) window_stack_remove(s_window, true);
}
