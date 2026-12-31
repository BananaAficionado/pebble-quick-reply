#pragma once
#include "comm.h"
#include "fx.h"
#include "sizes.h"

// The colours chosen on the phone. Apps can't see the watch's own accent colour.
typedef struct {
  GColor back, fore, dim, bubble;
  GColor accent, on_accent, accent_text;
  GColor good, on_good, bad, on_bad;  // For what worked and what didn't.
  GColor chosen;  // The accent colour, even while a chat is in its app's.
  int style;
  int closes;  // Seconds until a message nobody touches goes away, or 0 for never.
} Look;
extern Look g_look;
void look_init(void);
void look_set(const char *dark, const char *accent, const char *style, const char *closes);
// Uses this app's colour as the accent from here on, if somebody chose that. "" goes back to their own.
void look_for(const char *service);
// The colour if it can be read on the background, or else that of other words.
GColor readable(GColor color);
GColor legible_on(GColor color);
int brightness(GColor color);
#define ACCENT g_look.accent
// How chats show which app they're in. src/pkjs/index.js has the same numbers.
#define STYLE_GROUP 1
#define STYLE_NAME 2
#define STYLE_ICON 4
#define STYLE_COLOR 8
// Without colours, everything is solid black or white, and what isn't one's own is outlined.
#define MONO PBL_IF_COLOR_ELSE(false, true)

// The conversation being read or answered.
typedef struct {
  char id[ID_SIZE];
  char name[64];
  char service[16];
  bool can_reply;
  int unread;  // Opens at the first of these, if they don't all fit.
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

// The most room a photo has. src/pkjs/index.js asks for the same.
#define PHOTO_W FIT(160, 144, 100)
#define PHOTO_H FIT(120, 110, 76)
// `changed` is called whenever they need drawing again.
void photos_init(void (*changed)(void));
// `photos` below is what the phone says about those in a message: the first one's number, and how many there are.
int photos_count(const char *photos);
bool photos_add(int number, const uint8_t *png, size_t size);
// One that can't be had, or 0 for all that were asked for.
void photos_missing(int number);
void photos_clear(void);
// Call before drawing any, so that it's known which are out of sight.
void photos_frame(void);
// Shows the next (1) or last (-1) one. False if there's none that way.
bool photos_step(const char *photos, int by);
// With a finger, by `dx` in all.
void photos_drag(const char *photos, int dx);
void photos_let_go(const char *photos, int dx, int speed);

// What a photo shows, outlined so that it can't be taken for what somebody wrote, with the photos in it under the words.
#define NOTE_PAD 8
GSize photos_size(const char *photos);
GSize note_words(const char *note, int width);
int note_height(const char *note, const char *photos, int width);
// Where in it the photos are.
GRect note_photos(GRect box, const char *photos);
// `in_sight` fetches the photo showing, and `ahead` the next one too.
void draw_note(GContext *ctx, GRect box, const char *note, const char *photos, GColor outline, GTextAlignment align, bool in_sight, bool ahead);

// A speech bubble that hops from side to side while something is on its way, `ms` after it started, leaving a conversation
// behind. As `rest` goes to 1000 it settles into the icon of a message, around `c`. Only a `busy` one has anything in it.
void draw_wait(GContext *ctx, GPoint c, GColor bubble, GColor back, int ms, int rest, bool busy);
// The bubble on a layer of its own. Starts hidden.
Layer *wait_layer_create(GRect frame);
void wait_layer_show(Layer *layer, bool shown);
void wait_layer_destroy(Layer *layer);

void chat_window_push(void);
void chat_window_remove(void);
void chat_window_refresh(void);
void chat_window_messages(const char *data, const char *error);
// Makes room for a photo that came.
void chat_window_thumb(void);
void chat_window_photos(void);
bool chat_window_shows(const char *id);
bool chat_window_on_top(void);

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
// The app's icon and name, whichever `shows` has, and then the age if there is one.
void draw_app(GContext *ctx, const char *service, const char *age, int shows, GFont font, GRect box, GTextAlignment align,
              GColor text, GColor icon);

// The app acting as a notification: it opens on the latest message and closes after.
extern bool g_popup;
void popup_window_push(void);
void popup_window_look(void);
void popup_window_message(const char *data, const char *error);
// Changes a message's words where it is, without showing it again.
void popup_window_described(const char *data);
void popup_window_thumb(void);
void popup_window_photos(void);
// Shows the next message underneath, if there is one.
bool popup_next(void);
bool popup_waiting(void);
// Closes the chat that a popup opened, without leaving the popup.
void popup_end_chat(void);
void popup_close(bool replied);
// Somebody touched the watch: they've read what's showing, and it no longer closes so soon. Does nothing for a chat from the list.
void popup_touched(void);
// Somebody is answering, so it no longer closes by itself at all.
void popup_hold(void);
// Leaves a chat that opened by itself, for the next message or the watchface.
void popup_leave_chat(void);
// The chat last read in a popup that then closed, for the phone to pass on, or "".
const char *popup_last_read(void);
