#include "ui.h"

Chat g_chat;
Table g_canned;
Table g_suggestions;
bool g_suggesting;

static Window *s_window;
static MenuLayer *s_menu;
static TextLayer *s_status;
static Layer *s_wait;
static Table s_threads;
static char s_offline[60];
static char s_message[100];
static AppTimer *s_ready_timer;
static bool s_open_newest;
bool g_popup;

static void show_status(const char *text, bool failed) {
  window_set_background_color(s_window, failed ? g_look.bad : g_look.back);
  text_layer_set_text_color(s_status, failed ? g_look.on_bad : g_look.fore);
  snprintf(s_message, sizeof(s_message), "%s", text ? text : "");
  text_layer_set_text(s_status, s_message);
  layer_set_hidden(text_layer_get_layer(s_status), !text);
  layer_set_hidden(menu_layer_get_layer(s_menu), text != NULL);
  wait_layer_show(s_wait, false);
}

static void show_waiting(void) {
  show_status("", false);
  wait_layer_show(s_wait, true);
}

// One more row than there are conversations: refresh.
static uint16_t row_count(MenuLayer *menu, uint16_t section, void *context) { return s_threads.count + 1; }

static int16_t row_height(MenuLayer *menu, MenuIndex *index, void *context) { return FIT(86, 74, 56); }

GColor service_color(const char *service) {
  if (MONO) return ACCENT;  // Its name is always beside it.
  if (!strcmp(service, "imessage")) return GColorIslamicGreen;
  if (!strcmp(service, "whatsapp")) return GColorJaegerGreen;
  if (!strcmp(service, "messenger")) return GColorBlueMoon;
  if (!strcmp(service, "slack")) return GColorPurple;
  if (!strcmp(service, "telegram")) return GColorVividCerulean;
  if (!strcmp(service, "signal")) return GColorElectricUltramarine;
  if (!strcmp(service, "instagram")) return GColorJazzberryJam;
  if (!strcmp(service, "discord")) return GColorVeryLightBlue;
  return ACCENT;
}

const char *service_name(const char *service) {
  const char *const names[][2] = {{"imessage", "iMessage"}, {"whatsapp", "WhatsApp"}, {"messenger", "Messenger"},
                                  {"telegram", "Telegram"}, {"signal", "Signal"}, {"instagram", "Instagram"},
                                  {"discord", "Discord"}, {"slack", "Slack"},
                                  {"gmail", "Gmail"}, {"demo", "Demo"}, {"test", "Test"}};
  for (unsigned i = 0; i < ARRAY_LENGTH(names); i++) {
    if (!strcmp(service, names[i][0])) return names[i][1];
  }
  return service;
}

static void draw_row(GContext *ctx, const Layer *cell, MenuIndex *index, void *context) {
  GRect b = layer_get_bounds(cell);
  if (index->row == s_threads.count) {
    if (s_offline[0] && !MONO) {  // There it would look selected.
      graphics_context_set_fill_color(ctx, g_look.bad);
      graphics_fill_rect(ctx, b, 0, GCornerNone);
      graphics_context_set_text_color(ctx, g_look.on_bad);
    }
    menu_cell_basic_draw(ctx, cell, "Refresh", s_offline[0] ? s_offline : NULL, NULL);
    return;
  }
  const char **t = s_threads.cell[index->row];
  bool unread = t[5][0] == '1';
  bool highlighted = menu_cell_layer_is_highlighted(cell);
  GFont font = fonts_get_system_font(unread ? FONT_BODY_BOLD : FONT_BODY);
  const char *title = t[2];
  char from[40];
  snprintf(from, sizeof(from), "%s · %s", service_name(t[1]), t[4]);
  // Round rows away from the middle are cut short by the edge.
  int left = FIT(44, 26, 22), side = FIT(highlighted ? 24 : 52, 26, 22), dot = 12;
  GRect box = GRect(left, FIT(4, 0, 0), b.size.w - left - FIT(44, 8, 6), 30);
  if (PBL_IF_ROUND_ELSE(true, false)) {
    GSize size = graphics_text_layout_get_content_size(title, font, box, GTextOverflowModeTrailingEllipsis, TEXT_ALIGN);
    dot = (b.size.w - size.w) / 2 - 12;
  }
  graphics_draw_text(ctx, title, font, box, GTextOverflowModeTrailingEllipsis, TEXT_ALIGN, NULL);
  if (unread) {
    graphics_context_set_fill_color(ctx, highlighted ? g_look.on_accent : service_color(t[1]));
    graphics_fill_circle(ctx, GPoint(dot, FIT(21, 17, 13)), FIT(5, 5, 4));
  }
  graphics_draw_text(ctx, from, fonts_get_system_font(FONT_SMALL_BOLD),
                     GRect(left, FIT(31, 26, 19), b.size.w - left - FIT(left, 8, 6), 22),
                     GTextOverflowModeTrailingEllipsis, TEXT_ALIGN, NULL);
  graphics_draw_text(ctx, t[3], fonts_get_system_font(FONT_SMALL),
                     GRect(side, FIT(52, 46, 34), b.size.w - side - FIT(side, 8, 6), 22),
                     GTextOverflowModeTrailingEllipsis, TEXT_ALIGN, NULL);
}

static void open_chat(int row) {
  const char **t = s_threads.cell[row];
  t[5] = "0";  // Read now. The server remembers too.
  snprintf(g_chat.id, sizeof(g_chat.id), "%s", t[0]);
  snprintf(g_chat.name, sizeof(g_chat.name), "%s", t[2]);
  snprintf(g_chat.service, sizeof(g_chat.service), "%s", t[1]);
  g_chat.can_reply = t[6][0] == '1';
  chat_window_push();
}

static void on_select(MenuLayer *menu, MenuIndex *index, void *context) {
  if (index->row < s_threads.count) {
    open_chat(index->row);
  } else {
    show_waiting();
    inbox_refresh();
  }
}

void inbox_refresh(void) { comm_request("threads", "", NULL); }

static void on_no_phone(void *unused) {
  s_ready_timer = NULL;
  const char *error = "No answer from the Pebble app on your phone";
  if (g_popup) popup_window_message(NULL, error);
  else show_status(error, true);
}

static void apply_look(void) {
  popup_window_look();
  if (!s_menu) return;
  menu_layer_set_normal_colors(s_menu, g_look.back, g_look.fore);
  menu_layer_set_highlight_colors(s_menu, ACCENT, g_look.on_accent);
  window_set_background_color(s_window, g_look.back);
  text_layer_set_text_color(s_status, g_look.fore);
}

static void on_message(const char *cmd, uint32_t seq, const char *id, const char *data, const char *error) {
  bool current = !strcmp(id, g_chat.id);
  if (!strcmp(cmd, "ready")) {
    if (s_ready_timer) app_timer_cancel(s_ready_timer);
    s_ready_timer = NULL;
    setup_window_remove();
    if (g_popup) comm_request("newest", "", NULL);
    else inbox_refresh();
  } else if (!strcmp(cmd, "setup")) {
    setup_window_push();
  } else if (!strcmp(cmd, "look")) {
    static Table look;
    table_parse(&look, data);
    if (look.count) look_set(look.cell[0][0], look.cell[0][1]);
    table_free(&look);
    apply_look();
  } else if (!strcmp(cmd, "popup")) {
    // A test sent from the settings page while the list is open.
    if (!g_popup) {
      if (!data[0] || window_stack_get_top_window() != s_window) return;
      g_popup = true;
      popup_window_push();
    }
    popup_window_message(data, error);
  } else if (!strcmp(cmd, "described")) {
    popup_window_described(data);
  } else if (!strcmp(cmd, "threads") && s_menu) {
    s_offline[0] = 0;
    if (error) {
      show_status(error, true);
      return;
    }
    table_parse(&s_threads, data);
    menu_layer_reload_data(s_menu);
    show_status(NULL, false);
    if (s_open_newest && s_threads.count) open_chat(0);
    s_open_newest = false;
  } else if (!strcmp(cmd, "offline") && s_menu) {
    snprintf(s_offline, sizeof(s_offline), "%s", data);
    menu_layer_reload_data(s_menu);
  } else if (!strcmp(cmd, "canned")) {
    table_parse(&g_canned, data);
  } else if (!strcmp(cmd, "messages") && current) {
    chat_window_messages(data, error);
  } else if (!strcmp(cmd, "suggest") && current) {
    g_suggesting = false;
    table_parse(&g_suggestions, error ? "" : data);
    reply_window_update();
  } else if (!strcmp(cmd, "reply")) {
    confirm_window_result(seq, error);
  }
}

static void on_thumb(const char *id, const char *number, const uint8_t *png, size_t size) {
  // One for a chat that has since been closed would only push out those of the chat showing.
  if (!g_popup && !chat_window_shows(id)) return;
  if (!thumbs_add(number, png, size)) return;
  popup_window_thumb();
  chat_window_thumb();
}

static void load(Window *window) {
  Layer *root = window_get_root_layer(window);
  GRect bounds = layer_get_bounds(root);
  s_menu = menu_layer_create(bounds);
  menu_layer_set_callbacks(s_menu, NULL, (MenuLayerCallbacks){
    .get_num_rows = row_count, .get_cell_height = row_height, .draw_row = draw_row, .select_click = on_select});
  menu_layer_set_click_config_onto_window(s_menu, window);
  layer_add_child(root, menu_layer_get_layer(s_menu));
  s_status = text_layer_create(GRect(EDGE, bounds.size.h / 3, bounds.size.w - 2 * EDGE, bounds.size.h / 2));
  text_layer_set_font(s_status, fonts_get_system_font(FONT_BODY_BOLD));
  text_layer_set_text_alignment(s_status, GTextAlignmentCenter);
  text_layer_set_background_color(s_status, GColorClear);
  layer_add_child(root, text_layer_get_layer(s_status));
  s_wait = wait_layer_create(bounds);
  layer_add_child(root, s_wait);
  apply_look();
  show_waiting();
}

static void unload(Window *window) {
  wait_layer_destroy(s_wait);
  text_layer_destroy(s_status);
  menu_layer_destroy(s_menu);
  s_menu = NULL;
}

int main(void) {
  look_init();
  // From a held button, someone is usually answering what just buzzed.
  s_open_newest = launch_reason() == APP_LAUNCH_QUICK_LAUNCH;
  // An iPhone automation opened it because a message arrived.
  g_popup = launch_reason() == APP_LAUNCH_PHONE;
  if (g_popup) {
    popup_window_push();
  } else {
    s_window = window_create();
    window_set_window_handlers(s_window, (WindowHandlers){.load = load, .unload = unload});
    window_stack_push(s_window, true);
  }
#ifdef PBL_TOUCH
  // Lists and long messages scroll with a finger, and a swipe right goes back.
  app_touch_navigation_enable(true);
#endif
  comm_init(on_message, on_thumb);
  s_ready_timer = app_timer_register(15000, on_no_phone, NULL);
  app_event_loop();
  thumbs_clear();
  table_free(&s_threads);
  table_free(&g_canned);
  table_free(&g_suggestions);
  if (s_window) window_destroy(s_window);
}
