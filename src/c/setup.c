#include "ui.h"

// Shown until the phone has been paired with a server: the app can do nothing without one.
#define HEADING_HEIGHT FIT(64, 34, 28)

static Window *s_window;
static ScrollLayer *s_scroll;
static TextLayer *s_heading, *s_steps;

static const char STEPS[] =
    "This app needs a free server that you run at home.\n\n"
    "1. Start the server\n2. Connect your iPhone\n3. Pair them\n4. Make the iPhone shortcut\n\n"
    "The steps are in the Pebble app, in Quick Reply's settings.";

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
  scroll_layer_set_callbacks(s_scroll, (ScrollLayerCallbacks){.click_config_provider = click_config});
  scroll_layer_set_click_config_onto_window(s_scroll, window);
  int width = b.size.w - 2 * EDGE;
  s_heading = add_text("Setup needed", FONT_NAME, GRect(EDGE, FIT(26, 4, 2), width, 34));
  s_steps = add_text(STEPS, FONT_BODY, GRect(EDGE, HEADING_HEIGHT, width, 2000));
  int height = text_layer_get_content_size(s_steps).h + 10;
  text_layer_set_size(s_steps, GSize(width, height));
  scroll_layer_set_content_size(s_scroll, GSize(b.size.w, HEADING_HEIGHT + height + FIT(60, 12, 10)));
  layer_add_child(root, scroll_layer_get_layer(s_scroll));
}

static void unload(Window *window) {
  text_layer_destroy(s_heading);
  text_layer_destroy(s_steps);
  scroll_layer_destroy(s_scroll);
  window_destroy(window);
  s_window = NULL;
}

void setup_window_push(void) {
  if (s_window) return;
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){.load = load, .unload = unload});
  window_set_background_color(s_window, ACCENT);
  window_stack_push(s_window, true);
}

void setup_window_remove(void) {
  if (s_window) window_stack_remove(s_window, true);
}
