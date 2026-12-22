#pragma once
#include "comm.h"
#include "fx.h"
#include "sizes.h"

// The colours chosen on the phone. Apps can't see the watch's own accent colour.
typedef struct {
  GColor back, fore, dim, bubble;
  GColor accent, on_accent, accent_text;
} Look;
extern Look g_look;
void look_init(void);
void look_set(const char *dark, const char *accent);
GColor legible_on(GColor color);
#define ACCENT g_look.accent
#define ERROR_RED GColorDarkCandyAppleRed

// The conversation being read or answered.
typedef struct {
  char id[ID_SIZE];
  char name[64];
  char service[16];
  bool can_reply;
} Chat;

extern Chat g_chat;
extern Table g_canned;
extern Table g_suggestions;
extern bool g_suggesting;

// Draws what the select button does, at the edge beside it.
void draw_select_hint(Layer *layer, GContext *ctx);
// Where the arrow is, and what a finger can tap to reply. It covers no more than that, because the
// layer a finger lands on is the one that scrolls.
#define HINT_FRAME(screen) GRect((screen).size.w - 52, (screen).size.h / 2 - 48, 52, 96)
// The same, slid out past the edge by `out` pixels.
void draw_hint(GContext *ctx, GRect bounds, GColor circle, GColor arrow, int out);

void chat_window_push(void);
void chat_window_remove(void);
void chat_window_messages(const char *data, const char *error);

void reply_window_push(void);
void reply_window_update(void);

// `from_y` is the middle of the menu row the words are leaving.
void confirm_window_push(const char *text, int from_y);
void confirm_window_result(uint32_t seq, const char *error);

void inbox_refresh(void);

// What to do before the app is any use. Goes away once the phone is paired.
void setup_window_push(void);
void setup_window_remove(void);

GColor service_color(const char *service);
// The app a conversation is in, such as "WhatsApp".
const char *service_name(const char *service);

// The app acting as a notification: it opens on the latest message and closes after.
extern bool g_popup;
void popup_window_push(void);
void popup_window_look(void);
void popup_window_message(const char *data, const char *error);
// Shows the next message underneath, if there is one.
bool popup_next(void);
void popup_close(bool replied);
