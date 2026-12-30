#include "ui.h"

#define KEY_DARK 1
#define KEY_ACCENT 2
#define KEY_STYLE 3
#define KEY_CLOSES 4

Look g_look;
static bool s_dark;
static char s_service[16];  // The app whose colour is in use.

// 0 for black to 18 for white, as bright as the eye takes it to be.
int brightness(GColor c) { return 2 * c.r + 3 * c.g + c.b; }

GColor readable(GColor color) {
  bool clear = s_dark ? brightness(color) >= 6 : brightness(color) <= 9;
  return clear ? color : g_look.fore;
}

static void work_out(void) {
  bool dark = s_dark;
  g_look.back = dark ? GColorBlack : GColorWhite;
  g_look.fore = dark ? GColorWhite : GColorBlack;
  g_look.dim = dark ? GColorLightGray : GColorDarkGray;
  g_look.bubble = dark ? GColorDarkGray : GColorLightGray;
  GColor accent = s_service[0] && g_look.style & STYLE_COLOR ? service_color(s_service) : g_look.chosen;
  if (MONO) accent = g_look.fore;
  g_look.accent = accent;
  g_look.on_accent = legible_on(accent);
  bool readable = dark ? brightness(accent) >= 7 : brightness(accent) <= 9;
  g_look.accent_text = readable ? accent : g_look.fore;
  g_look.good = MONO ? g_look.on_accent : GColorIslamicGreen;
  g_look.on_good = MONO ? accent : GColorWhite;
  g_look.bad = MONO ? accent : GColorDarkCandyAppleRed;
  g_look.on_bad = MONO ? g_look.on_accent : GColorWhite;
}

GColor legible_on(GColor color) { return brightness(color) > 9 ? GColorBlack : GColorWhite; }

void look_for(const char *service) {
  snprintf(s_service, sizeof(s_service), "%s", service);
  work_out();
}

// Kept on the watch, so a popup opens in the right colours without waiting for the phone.
void look_init(void) {
  g_look.chosen = GColorCobaltBlue;
  if (persist_exists(KEY_ACCENT)) g_look.chosen.argb = persist_read_int(KEY_ACCENT);
  g_look.style = persist_exists(KEY_STYLE) ? persist_read_int(KEY_STYLE) : STYLE_NAME;
  g_look.closes = persist_exists(KEY_CLOSES) ? persist_read_int(KEY_CLOSES) : 15;
  s_dark = persist_read_bool(KEY_DARK);
  work_out();
}

void look_set(const char *dark, const char *accent, const char *style, const char *closes) {
  s_dark = dark[0] == '1';
  g_look.chosen = GColorFromHEX(atoi(accent));
  g_look.style = atoi(style);
  g_look.closes = atoi(closes);
  persist_write_bool(KEY_DARK, s_dark);
  persist_write_int(KEY_ACCENT, g_look.chosen.argb);
  persist_write_int(KEY_STYLE, g_look.style);
  persist_write_int(KEY_CLOSES, g_look.closes);
  work_out();
}
