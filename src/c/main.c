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
// The list in order, and where each section of it starts. Without groups there is one section.
static uint8_t s_order[MAX_ROWS], s_start[MAX_ROWS + 1], s_sections;
static char s_apps[9][12];  // The order somebody chose for the groups, or empty.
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

static bool grouped(void) { return g_look.style & STYLE_GROUP; }

// Adds a section with all of an app's chats, or with every chat if there are no groups.
static void place(const char *service) {
  int placed = s_start[s_sections];
  for (int i = 0; i < s_sections; i++) {
    if (!grouped() || !strcmp(s_threads.cell[s_order[s_start[i]]][1], service)) return;
  }
  for (int i = 0; i < s_threads.count; i++) {
    if (!grouped() || !strcmp(s_threads.cell[i][1], service)) s_order[placed++] = i;
  }
  if (placed > s_start[s_sections]) s_start[++s_sections] = placed;
}

// First the apps somebody put in order. Chats come newest first, so of the others the one with the newest message leads.
static void arrange(void) {
  s_sections = 0;
  for (unsigned i = 0; grouped() && i < ARRAY_LENGTH(s_apps); i++) place(s_apps[i]);
  for (int i = 0; i < s_threads.count; i++) place(s_threads.cell[i][1]);
}

// One more section than there are groups: refresh.
static uint16_t section_count(MenuLayer *menu, void *context) { return s_sections + 1; }

static uint16_t row_count(MenuLayer *menu, uint16_t section, void *context) {
  return section < s_sections ? s_start[section + 1] - s_start[section] : 1;
}

static const char **chat_at(const MenuIndex *index) { return s_threads.cell[s_order[s_start[index->section] + index->row]]; }

static int16_t header_height(MenuLayer *menu, uint16_t section, void *context) {
  return grouped() && section < s_sections ? FIT(34, 30, 22) : 0;
}

static void draw_header(GContext *ctx, const Layer *cell, uint16_t section, void *context) {
  if (!grouped() || section >= s_sections) return;
  GRect b = layer_get_bounds(cell);
  graphics_context_set_fill_color(ctx, g_look.back);
  graphics_fill_rect(ctx, b, 0, GCornerNone);
  const char *service = s_threads.cell[s_order[s_start[section]]][1];
  int shows = STYLE_NAME | (g_look.style & STYLE_ICON);
  draw_app(ctx, service, "", shows, fonts_get_system_font(FONT_SMALL_BOLD), GRect(FIT(44, 8, 6), FIT(5, 2, 1), b.size.w - FIT(88, 16, 12), 24),
           TEXT_ALIGN, readable(service_color(service)), service_color(service));
  graphics_context_set_stroke_color(ctx, MONO ? g_look.fore : g_look.bubble);
  graphics_draw_line(ctx, GPoint(0, b.size.h - 1), GPoint(b.size.w, b.size.h - 1));
}

static int16_t row_height(MenuLayer *menu, MenuIndex *index, void *context) { return FIT(86, 74, 56); }

static void draw_row(GContext *ctx, const Layer *cell, MenuIndex *index, void *context) {
  GRect b = layer_get_bounds(cell);
  if (index->section >= s_sections) {
    if (s_offline[0] && !MONO) {  // There it would look selected.
      graphics_context_set_fill_color(ctx, g_look.bad);
      graphics_fill_rect(ctx, b, 0, GCornerNone);
      graphics_context_set_text_color(ctx, g_look.on_bad);
    }
    menu_cell_basic_draw(ctx, cell, "Refresh", s_offline[0] ? s_offline : NULL, NULL);
    return;
  }
  const char **t = chat_at(index);
  bool unread = t[5][0] == '1';
  bool highlighted = menu_cell_layer_is_highlighted(cell);
  GFont font = fonts_get_system_font(unread ? FONT_BODY_BOLD : FONT_BODY);
  const char *title = t[2];
  bool colored = g_look.style & STYLE_COLOR;
  GColor ink = highlighted ? g_look.on_accent : g_look.fore, app = service_color(t[1]);
  if (highlighted && colored && !MONO) {
    graphics_context_set_fill_color(ctx, app);
    graphics_fill_rect(ctx, b, 0, GCornerNone);
    ink = legible_on(app);
  }
  graphics_context_set_text_color(ctx, ink);
  // Round rows away from the middle are cut short by the edge.
  int left = FIT(44, 26, 22), side = FIT(highlighted ? 24 : 52, 26, 22), dot = 12;
  GRect box = GRect(left, FIT(4, 0, 0), b.size.w - left - FIT(44, 8, 6), 30);
  if (PBL_IF_ROUND_ELSE(true, false)) {
    GSize size = graphics_text_layout_get_content_size(title, font, box, GTextOverflowModeTrailingEllipsis, TEXT_ALIGN);
    dot = (b.size.w - size.w) / 2 - 12;
  }
  graphics_draw_text(ctx, title, font, box, GTextOverflowModeTrailingEllipsis, TEXT_ALIGN, NULL);
  if (unread) {
    graphics_context_set_fill_color(ctx, highlighted ? ink : app);
    graphics_fill_circle(ctx, GPoint(dot, FIT(21, 17, 13)), FIT(5, 5, 4));
  }
  // A group's heading has already said which app.
  draw_app(ctx, t[1], t[4], grouped() ? 0 : g_look.style, fonts_get_system_font(FONT_SMALL_BOLD),
           GRect(left, FIT(31, 26, 19), b.size.w - left - FIT(left, 8, 6), 22), TEXT_ALIGN,
           colored && !highlighted ? readable(app) : ink, highlighted ? ink : app);
  graphics_context_set_text_color(ctx, ink);
  graphics_draw_text(ctx, t[3], fonts_get_system_font(FONT_SMALL),
                     GRect(side, FIT(52, 46, 34), b.size.w - side - FIT(side, 8, 6), 22),
                     GTextOverflowModeTrailingEllipsis, TEXT_ALIGN, NULL);
}

static void open_chat(const char **t) {
  t[5] = "0";  // Read now. The server remembers too.
  snprintf(g_chat.id, sizeof(g_chat.id), "%s", t[0]);
  snprintf(g_chat.name, sizeof(g_chat.name), "%s", t[2]);
  snprintf(g_chat.service, sizeof(g_chat.service), "%s", t[1]);
  g_chat.can_reply = t[6][0] == '1';
  g_chat.unread = 0;
  look_for(g_chat.service);
  chat_window_push();
}

static void on_select(MenuLayer *menu, MenuIndex *index, void *context) {
  if (index->section < s_sections) {
    open_chat(chat_at(index));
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

static void list_changed(void) {
  arrange();
  menu_layer_reload_data(s_menu);
  menu_layer_set_selected_index(s_menu, MenuIndex(0, 0), PBL_IF_ROUND_ELSE(MenuRowAlignCenter, MenuRowAlignTop), false);
  // Or the first heading would be just out of sight.
  if (PBL_IF_RECT_ELSE(true, false)) scroll_layer_set_content_offset(menu_layer_get_scroll_layer(s_menu), GPointZero, false);
}

static void on_message(const char *cmd, uint32_t seq, const char *id, const char *data, const char *error) {
  bool current = !strcmp(id, g_chat.id);
  if (!strcmp(cmd, "ready")) {
    if (s_ready_timer) app_timer_cancel(s_ready_timer);
    s_ready_timer = NULL;
    setup_window_remove();
    if (g_popup) comm_request("newest", "", popup_last_read());
    else comm_request("threads", "", popup_last_read());
  } else if (!strcmp(cmd, "setup")) {
    setup_window_push();
  } else if (!strcmp(cmd, "look")) {
    static Table look;
    table_parse(&look, data);
    if (look.count) look_set(look.cell[0][0], look.cell[0][1], look.cell[0][2], look.cell[0][3]);
    for (unsigned i = 0; i < ARRAY_LENGTH(s_apps); i++) snprintf(s_apps[i], sizeof(s_apps[i]), "%s", look.cell[1][i]);
    table_free(&look);
    apply_look();
    if (s_menu) list_changed();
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
    list_changed();
    show_status(NULL, false);
    if (s_open_newest && s_threads.count) open_chat(s_threads.cell[0]);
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
  } else if (!strcmp(cmd, "thumb")) {
    photos_missing(atoi(data));
  } else if (!strcmp(cmd, "photo")) {
    photos_missing(0);  // The phone is out of reach.
  } else if (!strcmp(cmd, "reply")) {
    confirm_window_result(seq, error);
  }
}

static void on_thumb(const char *id, const char *number, const uint8_t *png, size_t size) {
  // One for a chat that has since been closed would only push out those of the chat showing.
  if (!g_popup && !chat_window_shows(id)) return;
  if (!photos_add(atoi(number), png, size)) return;
  popup_window_thumb();
  chat_window_thumb();
}

static void on_photos(void) {
  popup_window_photos();
  chat_window_photos();
}

static void load(Window *window) {
  Layer *root = window_get_root_layer(window);
  GRect bounds = layer_get_bounds(root);
  s_menu = menu_layer_create(bounds);
  menu_layer_set_callbacks(s_menu, NULL, (MenuLayerCallbacks){
    .get_num_sections = section_count, .get_num_rows = row_count, .get_cell_height = row_height, .draw_row = draw_row,
    .get_header_height = header_height, .draw_header = draw_header, .select_click = on_select});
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

// Back from a chat, which may have been in its app's colour.
static void appear(Window *window) {
  look_for("");
  apply_look();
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
    window_set_window_handlers(s_window, (WindowHandlers){.load = load, .appear = appear, .unload = unload});
    window_stack_push(s_window, true);
  }
#ifdef PBL_TOUCH
  // Lists and long messages scroll with a finger, and a swipe right goes back.
  app_touch_navigation_enable(true);
#endif
  photos_init(on_photos);
  comm_init(on_message, on_thumb);
  s_ready_timer = app_timer_register(15000, on_no_phone, NULL);
  app_event_loop();
  photos_clear();
  table_free(&s_threads);
  table_free(&g_canned);
  table_free(&g_suggestions);
  if (s_window) window_destroy(s_window);
}
