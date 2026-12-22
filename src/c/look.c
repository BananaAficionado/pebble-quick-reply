#include "ui.h"

#define KEY_DARK 1
#define KEY_ACCENT 2

Look g_look;

// 0 for black to 18 for white, as bright as the eye takes it to be.
static int brightness(GColor c) { return 2 * c.r + 3 * c.g + c.b; }

static void work_out(bool dark, GColor accent) {
  g_look.accent = accent;
  g_look.back = dark ? GColorBlack : GColorWhite;
  g_look.fore = dark ? GColorWhite : GColorBlack;
  g_look.dim = dark ? GColorLightGray : GColorDarkGray;
  g_look.bubble = dark ? GColorDarkGray : GColorLightGray;
  g_look.on_accent = legible_on(accent);
  bool readable = dark ? brightness(accent) >= 7 : brightness(accent) <= 9;
  g_look.accent_text = readable ? accent : g_look.fore;
}

GColor legible_on(GColor color) { return brightness(color) > 9 ? GColorBlack : GColorWhite; }

// Kept on the watch, so a popup opens in the right colours without waiting for the phone.
void look_init(void) {
  GColor accent = GColorCobaltBlue;
  if (persist_exists(KEY_ACCENT)) accent.argb = persist_read_int(KEY_ACCENT);
  work_out(persist_read_bool(KEY_DARK), accent);
}

void look_set(const char *dark, const char *accent) {
  GColor color = GColorFromHEX(atoi(accent));
  persist_write_bool(KEY_DARK, dark[0] == '1');
  persist_write_int(KEY_ACCENT, color.argb);
  work_out(dark[0] == '1', color);
}
