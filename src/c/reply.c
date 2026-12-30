#include "ui.h"
#include "touch.h"

#define ROW FIT(66, 60, 46)
#define BUTTON_HEIGHT FIT(34, 34, 28)
#define BUTTON_Y(screen) FIT(202, (screen) - 44, (screen) - 34)
#define TITLE_Y FIT(22, 6, 3)

static Window *s_menu_window;
static MenuLayer *s_menu;
static DictationSession *s_dictation;

static Window *s_confirm_window;
static Layer *s_confirm_layer;
static char s_text[600];
static char s_result[100];
static uint32_t s_sending;
static AppTimer *s_close_timer;
static enum { ASKING, SENDING, FLYING, SENT, FAILED } s_state;

static Fx s_fx;
static int s_from_y;  // The middle of the row the words came from.
static int s_grow;    // The menu's highlight stretching to fill the screen.
static int s_bubble;  // The words gathering into a bubble.
static int s_fly;     // The bubble leaving.
static int s_result_in;
static AppTimer *s_wait_timer;
static int s_since, s_waited, s_cost;  // When it started waiting, for replies or to send, for how long, and what a frame takes.

// While replies are on their way, dots hold their places. Then they type themselves in, one a little
// after another.
#define PLACES 3
#define CHAR_MS 32
#define ROW_DELAY_MS 220
#define TYPING_MOST_MS 1800
static bool s_waiting;  // The menu is showing places rather than replies.
static Fx s_typing_fx;
static int s_typing_ms, s_typed_ms;
static bool s_typing;

static void next_frame(void *unused) {
  s_wait_timer = NULL;
  bool thinking = s_menu_window && g_suggesting, sending = s_confirm_window && s_state == SENDING;
  if (!thinking && !sending) return;
  s_waited = fx_clock() - s_since;
  if (sending) layer_mark_dirty(s_confirm_layer);
  else layer_mark_dirty(menu_layer_get_layer(s_menu));
  s_wait_timer = app_timer_register(sending ? FX_FRAME_MS(s_cost) : FX_DOTS_MS * FX_SLOW, next_frame, NULL);
}

static void start_waiting(void) {
  s_since = fx_clock();
  s_waited = 0;
  if (!s_wait_timer) next_frame(NULL);
}

// The rows: suggestions (or one saying they're coming), dictate, then canned replies.
static int suggestion_rows(void) { return g_suggesting ? PLACES : g_suggestions.count; }

static uint16_t row_count(MenuLayer *menu, uint16_t section, void *context) {
  return suggestion_rows() + 1 + g_canned.count;
}

static const char *row_text(int row) {
  int suggestions = suggestion_rows();
  if (row < suggestions) return g_suggesting ? "" : g_suggestions.cell[row][0];
  if (row == suggestions) return "Dictate";
  return g_canned.cell[row - suggestions - 1][0];
}

static int16_t row_height(MenuLayer *menu, MenuIndex *index, void *context) { return ROW; }

#define ALL 1000

// How many letters of a reply to show. 0 while it's still being waited for.
static int letters_typed(int row) {
  if (g_suggesting) return 0;
  if (!s_typing) return ALL;
  int ms = s_typed_ms - row * ROW_DELAY_MS;
  return ms > 0 ? ms / CHAR_MS + 1 : 0;
}

static const char *first_letters(const char *text, int count) {
  static char out[256];
  if (count == ALL) return text;
  const char *end = text;
  for (; *end && count; count--) {
    do end++; while ((*end & 0xc0) == 0x80);  // The rest of a letter that takes several bytes.
  }
  size_t size = end - text;
  if (size >= sizeof(out)) return text;
  memcpy(out, text, size);
  out[size] = 0;
  return out;
}

static void draw_row(GContext *ctx, const Layer *cell, MenuIndex *index, void *context) {
  GRect b = layer_get_bounds(cell);
  int letters = index->row < suggestion_rows() ? letters_typed(index->row) : ALL;
  if (!letters) {
    // Each row's dots follow the ones above, so they ripple down the screen.
    fx_dots(ctx, grect_center_point(&b), menu_cell_layer_is_highlighted(cell) ? g_look.on_accent : g_look.accent_text,
            s_waited / FX_DOTS_MS + 1 - index->row);
    return;
  }
  const char *text = row_text(index->row);
  bool dictate = index->row == suggestion_rows();
  bool suggestion = index->row < suggestion_rows();
  GFont font = fonts_get_system_font(dictate || suggestion ? FONT_BODY_BOLD : FONT_BODY);
  if (!menu_cell_layer_is_highlighted(cell)) {
    graphics_context_set_text_color(ctx, suggestion ? g_look.accent_text : g_look.fore);
  }
  GRect box = GRect(FIT(26, 10, 6), 0, b.size.w - 2 * FIT(26, 10, 6), ROW - FIT(10, 6, 6));
  GSize size = graphics_text_layout_get_content_size(text, font, box, GTextOverflowModeTrailingEllipsis,
                                                     GTextAlignmentCenter);
  box.origin.y = (b.size.h - size.h) / 2 - 4;
  // Placed by the whole reply, so the lines stay where they are while it's typed.
  graphics_draw_text(ctx, first_letters(text, letters), font, box, GTextOverflowModeTrailingEllipsis,
                     GTextAlignmentCenter, NULL);
}

static int selected_y(void) {
  int top = scroll_layer_get_content_offset(menu_layer_get_scroll_layer(s_menu)).y;
  return top + menu_layer_get_selected_index(s_menu).row * ROW + ROW / 2;
}

static void on_dictated(DictationSession *session, DictationSessionStatus status, char *text, void *context) {
  if (status == DictationSessionStatusSuccess && text && text[0]) confirm_window_push(text, selected_y());
}

static void on_select(MenuLayer *menu, MenuIndex *index, void *context) {
  int suggestions = suggestion_rows();
  if (index->row < suggestions && g_suggesting) return;
  if (index->row != suggestions) {
    confirm_window_push(row_text(index->row), selected_y());
    return;
  }
  if (!s_dictation) {
    s_dictation = dictation_session_create(sizeof(s_text), on_dictated, NULL);
    // Our own screen confirms, and shows who it goes to.
    if (s_dictation) dictation_session_enable_confirmation(s_dictation, false);
  }
  if (s_dictation) dictation_session_start(s_dictation);
  else vibes_double_pulse();
}

static void on_typing(int p) {
  s_typed_ms = s_typing_ms * p / 1000;
  layer_mark_dirty(menu_layer_get_layer(s_menu));
}

static void on_typed(void) {
  s_typing = false;
  layer_mark_dirty(menu_layer_get_layer(s_menu));
}

void reply_window_update(void) {
  if (!s_menu_window) return;
  MenuIndex at = menu_layer_get_selected_index(s_menu);
  if (s_waiting && !g_suggesting && g_suggestions.count) {
    s_typing_ms = 0;
    for (int i = 0; i < g_suggestions.count; i++) {
      int ms = i * ROW_DELAY_MS + (int)strlen(g_suggestions.cell[i][0]) * CHAR_MS;
      if (ms > s_typing_ms) s_typing_ms = ms;
    }
    if (s_typing_ms > TYPING_MOST_MS) s_typing_ms = TYPING_MOST_MS;
    s_typing = true;
    fx_start(&s_typing_fx, s_typing_ms, Linear, on_typing, on_typed);
  }
  int places = s_waiting ? PLACES : 0;
  s_waiting = g_suggesting;
  menu_layer_reload_data(s_menu);
  // Fewer replies than places: keep the same row under the cursor.
  if (places && at.row >= places && suggestion_rows() != places) {
    menu_layer_set_selected_index(s_menu, MenuIndex(0, at.row - places + suggestion_rows()), MenuRowAlignCenter, false);
  }
}

static void menu_load(Window *window) {
  Layer *root = window_get_root_layer(window);
  s_menu = menu_layer_create(layer_get_bounds(root));
  menu_layer_set_callbacks(s_menu, NULL, (MenuLayerCallbacks){
    .get_num_rows = row_count, .get_cell_height = row_height, .draw_row = draw_row, .select_click = on_select});
  menu_layer_set_normal_colors(s_menu, g_look.back, g_look.fore);
  menu_layer_set_highlight_colors(s_menu, ACCENT, g_look.on_accent);
  menu_layer_set_click_config_onto_window(s_menu, window);
  layer_add_child(root, menu_layer_get_layer(s_menu));
  s_waiting = g_suggesting;
  s_typing = false;
  start_waiting();
}

static void menu_unload(Window *window) {
  fx_stop(&s_typing_fx);
  if (s_dictation) dictation_session_destroy(s_dictation);
  s_dictation = NULL;
  menu_layer_destroy(s_menu);
  window_destroy(window);
  s_menu_window = NULL;
}

void reply_window_push(void) {
  s_menu_window = window_create();
  window_set_window_handlers(s_menu_window, (WindowHandlers){.load = menu_load, .unload = menu_unload});
  window_set_background_color(s_menu_window, g_look.back);
  window_stack_push(s_menu_window, true);
}

static GFont s_font;
static GRect s_box;

// Finds the words' font and box, centred on the screen. Too slow to do for every frame.
static void fit_text(GRect b) {
  const char *const fonts[] = {FONT_NAME, FONT_BODY, FONT_SMALL};
  const int width = b.size.w - FIT(72, 44, 40), most = FIT(122, 112, 80);
  GFont font = NULL;
  GSize size = GSizeZero;
  for (int i = 0; i < 3; i++) {
    font = fonts_get_system_font(fonts[i]);
    size = graphics_text_layout_get_content_size(s_text, font, GRect(0, 0, width, 1000),
                                                 GTextOverflowModeWordWrap, GTextAlignmentCenter);
    if (size.h <= most) break;
  }
  if (size.h > most) size.h = most;
  s_box = GRect((b.size.w - width) / 2, (b.size.h - size.h) / 2 + FIT(2, 2, 0), width, size.h + 4);
  s_font = font;
}

static void draw_result(GContext *ctx, GRect b) {
  bool sent = s_state == SENT;
  GPoint middle = grect_center_point(&b);
  GColor ink = sent ? g_look.on_good : g_look.on_bad;
  graphics_context_set_fill_color(ctx, sent ? g_look.good : g_look.bad);
  graphics_fill_circle(ctx, middle, fx_mix(0, FIT(b.size.w * 6 / 10, 154, 113), s_result_in));
  if (s_result_in < 350) return;
  int p = (s_result_in - 350) * 1000 / 650;
  int rise = fx_mix(26, 0, p);
  graphics_context_set_text_color(ctx, ink);
  GFont font = fonts_get_system_font(FONT_NAME);
  if (sent) {
    // The tick draws itself: a short stroke down, then the long one up.
    GPoint a = GPoint(middle.x - 24, middle.y - 18), c = GPoint(middle.x - 7, middle.y - 1),
           e = GPoint(middle.x + 26, middle.y - 38);
    int first = p < 350 ? p * 1000 / 350 : 1000, second = p < 350 ? 0 : (p - 350) * 1000 / 650;
    graphics_context_set_stroke_color(ctx, ink);
    graphics_context_set_stroke_width(ctx, 7);
    graphics_draw_line(ctx, a, GPoint(fx_mix(a.x, c.x, first), fx_mix(a.y, c.y, first)));
    if (second) graphics_draw_line(ctx, c, GPoint(fx_mix(c.x, e.x, second), fx_mix(c.y, e.y, second)));
    graphics_draw_text(ctx, s_result, font, GRect(EDGE, middle.y + 14 + rise, b.size.w - 2 * EDGE, 34),
                       GTextOverflowModeWordWrap, GTextAlignmentCenter, NULL);
    return;
  }
  GRect box = GRect(EDGE, 0, b.size.w - 2 * EDGE, 140);
  GSize size = graphics_text_layout_get_content_size(s_result, font, box, GTextOverflowModeWordWrap,
                                                     GTextAlignmentCenter);
  box.origin.y = (b.size.h - size.h) / 2 - 5 + rise;
  graphics_draw_text(ctx, s_result, font, box, GTextOverflowModeWordWrap, GTextAlignmentCenter, NULL);
}

static GRect send_button(GRect b) { return GRect(b.size.w / 2 - 46, BUTTON_Y(b.size.h), 92, BUTTON_HEIGHT); }

static void draw_confirm_frame(Layer *layer, GContext *ctx) {
  GRect b = layer_get_bounds(layer);
  // Starts as the menu's highlighted row, which is where the words already are.
  int band = fx_mix(ROW, b.size.h, s_grow), centre = fx_mix(s_from_y, b.size.h / 2, s_grow);
  graphics_context_set_fill_color(ctx, ACCENT);
  graphics_fill_rect(ctx, GRect(0, centre - band / 2, b.size.w, band), 0, GCornerNone);

  int asides = fx_mix(70, 0, s_grow);
  if (s_state == ASKING || s_state == SENDING) {
    int gone = s_bubble * 70 / 1000;
    char title[80];
    snprintf(title, sizeof(title), "To %s", g_chat.name);
    graphics_context_set_text_color(ctx, g_look.on_accent);
    graphics_draw_text(ctx, title, fonts_get_system_font(FONT_KEY_GOTHIC_18_BOLD),
                       GRect(FIT(60, 10, 6), TITLE_Y - asides, b.size.w - 2 * FIT(60, 10, 6), 22), GTextOverflowModeTrailingEllipsis,
                       GTextAlignmentCenter, NULL);
    char on[24];
    snprintf(on, sizeof(on), "on %s", service_name(g_chat.service));
    graphics_draw_text(ctx, on, fonts_get_system_font(FONT_SMALL), GRect(0, TITLE_Y + FIT(18, 18, 17) - asides, b.size.w, 22),
                       GTextOverflowModeTrailingEllipsis, GTextAlignmentCenter, NULL);
    GRect button = send_button(b);
    button.origin.y += asides + gone;
    graphics_context_set_fill_color(ctx, g_look.on_accent);
    graphics_fill_rect(ctx, button, BUTTON_HEIGHT / 2, GCornersAll);
    graphics_context_set_text_color(ctx, ACCENT);
    button.origin.y -= 1;
    graphics_draw_text(ctx, "Send", fonts_get_system_font(FONT_BODY_BOLD), button,
                       GTextOverflowModeTrailingEllipsis, GTextAlignmentCenter, NULL);
    draw_hint(ctx, b, g_look.on_accent, ACCENT, fx_mix(40, 0, s_grow) + gone);
  }

  if (s_state != SENT && s_state != FAILED) {
    GRect box = s_box;
    box.origin.y += centre - b.size.h / 2;
    // Winds up by sinking a little, then shoots off the top, stretching as it speeds up.
    int up = 0, stretch = 0;
    if (s_fly > 0 && s_fly < 280) {
      up = -16 * s_fly / 280;
    } else if (s_fly >= 280) {
      int p = (s_fly - 280) * 1000 / 720;
      p = p * p / 1000;
      up = fx_mix(-16, b.size.h, p);
      stretch = fx_mix(0, 90, p);
    }
    // Hovers until it's off.
    int hover = sin_lookup(TRIG_MAX_ANGLE * (s_waited % 1400) / 1400) * 4 / TRIG_MAX_RATIO;
    if (s_bubble >= 1000 && s_fly < 280) up += hover * (280 - s_fly) / 280;
    box.origin.y -= up;
    if (s_bubble > 0) {
      int grow = fx_mix(-20, 0, s_bubble);
      GRect bubble = GRect(box.origin.x - 12 - grow, box.origin.y - 4 - grow, box.size.w + 24 + 2 * grow,
                           box.size.h + 16 + 2 * grow + stretch);
      graphics_context_set_fill_color(ctx, g_look.on_accent);
      graphics_fill_rect(ctx, bubble, 16, GCornersAll);
      if (stretch) {
        graphics_context_set_stroke_color(ctx, g_look.on_accent);
        graphics_context_set_stroke_width(ctx, 3);
        for (int i = -2; i <= 2; i++) {
          int x = b.size.w / 2 + i * b.size.w / 8, top = bubble.origin.y + bubble.size.h + 14 + (i & 1) * 16;
          graphics_draw_line(ctx, GPoint(x, top), GPoint(x, top + stretch - (i & 1) * 12));
        }
      }
    }
    graphics_context_set_text_color(ctx, s_bubble > 400 ? ACCENT : g_look.on_accent);
    graphics_draw_text(ctx, s_text, s_font, box, GTextOverflowModeTrailingEllipsis, GTextAlignmentCenter, NULL);
    if (s_state == SENDING && s_bubble >= 1000) fx_dots(ctx, GPoint(b.size.w / 2, BUTTON_Y(b.size.h) + BUTTON_HEIGHT / 2 + 3), g_look.on_accent, s_waited / FX_DOTS_MS + 1);
    return;
  }
  draw_result(ctx, b);
}

static void draw_confirm(Layer *layer, GContext *ctx) {
  int now = fx_clock();
  draw_confirm_frame(layer, ctx);
  s_cost = (fx_clock() - now) * FX_SLOW;
}

static void step(int *value, int p) {
  *value = p;
  layer_mark_dirty(s_confirm_layer);
}
static void on_grow(int p) { step(&s_grow, p); }
static void on_bubble(int p) {
  if (s_bubble < 1000 && p >= 1000) {  // The dots come in once the bubble has formed.
    s_since = fx_clock();
    s_waited = 0;
  }
  step(&s_bubble, p);
}
static void on_fly(int p) { step(&s_fly, p); }
static void on_result_in(int p) { step(&s_result_in, p); }

static void finish(void *unused) {
  s_close_timer = NULL;
  if (g_popup) {
    window_stack_remove(s_menu_window, false);
    if (!popup_waiting()) {
      popup_close(true);
      return;
    }
    popup_end_chat();
    window_stack_pop(true);
    popup_next();  // After that, as it may open a chat on top.
    return;
  }
  // Back to the inbox, where the conversation now shows the reply.
  window_stack_remove(s_menu_window, false);
  chat_window_remove();
  window_stack_pop(true);
  inbox_refresh();
}

static void show_result(void) {
  bool failed = s_state == FAILED;
  if (!failed) {
    s_state = SENT;
    vibes_short_pulse();
    s_close_timer = app_timer_register(1300 * FX_SLOW, finish, NULL);
  } else {
    vibes_long_pulse();
  }
  fx_start(&s_fx, 420, EaseOut, on_result_in, NULL);
}

void confirm_window_result(uint32_t seq, const char *error) {
  if (!s_confirm_window || seq != s_sending || s_state != SENDING) return;
  snprintf(s_result, sizeof(s_result), "%s", error ? error : "Sent");
  if (error) {
    s_state = FAILED;
    show_result();
    return;
  }
  s_state = FLYING;
  s_bubble = 1000;
  fx_start(&s_fx, 480, Linear, on_fly, show_result);
}

static void send(void) {
  if (s_state != ASKING) return;
  s_state = SENDING;
  s_grow = 1000;
  s_sending = comm_request("reply", g_chat.id, s_text);
  if (!s_sending) {
    s_state = FAILED;
    strcpy(s_result, "Not sent. Try again.");
    show_result();
    return;
  }
  fx_start(&s_fx, 260, EaseOutBack, on_bubble, NULL);
  start_waiting();
}

static void on_send(ClickRecognizerRef recognizer, void *context) { send(); }

// Only the button sends, so a second tap on a reply in the menu can't.
static void on_tap(GPoint at) {
  if (s_state == FAILED) {
    window_stack_pop(true);
    return;
  }
  GRect button = grect_inset(send_button(layer_get_bounds(s_confirm_layer)), GEdgeInsets(-10, -30, -24, -30));
  if (s_grow >= 1000 && grect_contains_point(&button, &at)) send();
}

#ifdef PBL_TOUCH
static void on_swipe(const Recognizer *recognizer, RecognizerEvent event) {
  if (event == RecognizerEvent_Completed && (s_state == ASKING || s_state == FAILED)) window_stack_pop(true);
}
#endif

static void confirm_clicks(void *context) {
  window_single_click_subscribe(BUTTON_ID_SELECT, on_send);
}

static void confirm_appear(Window *window) { taps_start(on_tap, NULL); }
static void confirm_disappear(Window *window) { taps_stop(); }

static void confirm_load(Window *window) {
  Layer *root = window_get_root_layer(window);
  s_confirm_layer = layer_create(layer_get_bounds(root));
  layer_set_update_proc(s_confirm_layer, draw_confirm);
  layer_add_child(root, s_confirm_layer);
#ifdef PBL_TOUCH
  window_set_touch_bridge_disabled(window, true);
  window_attach_recognizer(window, swipe_recognizer_create(on_swipe, NULL, SwipeDirection_Right));
#endif
  s_grow = s_bubble = s_fly = s_result_in = 0;
  fit_text(layer_get_bounds(root));
  fx_start(&s_fx, 340, EaseOutBack, on_grow, NULL);
}

static void confirm_unload(Window *window) {
  if (s_close_timer) app_timer_cancel(s_close_timer);
  s_close_timer = NULL;
  fx_stop(&s_fx);
  layer_destroy(s_confirm_layer);
  window_destroy(window);
  s_confirm_window = NULL;
}

void confirm_window_push(const char *text, int from_y) {
  s_from_y = from_y;
  snprintf(s_text, sizeof(s_text), "%s", text);
  s_state = ASKING;
  s_confirm_window = window_create();
  window_set_click_config_provider(s_confirm_window, confirm_clicks);
  window_set_window_handlers(s_confirm_window, (WindowHandlers){
    .load = confirm_load, .appear = confirm_appear, .disappear = confirm_disappear, .unload = confirm_unload});
  // It animates itself, out of the menu's highlighted row.
  window_stack_push(s_confirm_window, false);
}
