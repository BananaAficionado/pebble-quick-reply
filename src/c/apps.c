#include "ui.h"

// What tells one messaging app from another: its name, its colour and a small icon.

enum { BUBBLE, WHATSAPP, MESSENGER, GMAIL, SLACK, TELEGRAM, SIGNAL, INSTAGRAM, DISCORD };
#define ICON FIT(18, 18, 14)

// A bit for each pixel, a number for each row, lowest bit on the left.
static const uint32_t ICONS[][ICON] = {
#if defined(PBL_ROUND) || PBL_DISPLAY_WIDTH >= 200
  {0x0, 0xfc0, 0x7ff8, 0xfffc, 0x1fffe, 0x1fffe, 0x3ffff, 0x3ffff, 0x3ffff, 0x3ffff, 0x1fffe, 0x1fffe, 0xfffc, 0x7ff8, 0xff8, 0x3c, 0xc, 0x0},
  {0xfc0, 0x3ff0, 0x7078, 0xe01c, 0x1c06e, 0x180e6, 0x300e6, 0x300c3, 0x301c3, 0x30383, 0x31f07, 0x3be06, 0x1b806, 0x1c006, 0xe006, 0x7fff, 0x1fff, 0x3},
  {0xfc0, 0x3ff0, 0xfffc, 0xfffc, 0x1fffe, 0x39f7f, 0x38e3f, 0x3c41f, 0x3e08f, 0x3f1c7, 0x3ffe7, 0x1fffe, 0xfffc, 0xfffc, 0x3ff8, 0xff8, 0x38, 0x8},
  {0x0, 0x0, 0x1fffe, 0x3ffff, 0x37ffb, 0x33ff3, 0x38fc7, 0x3c78f, 0x3e31f, 0x3f03f, 0x3f87f, 0x3ffff, 0x3ffff, 0x3ffff, 0x3ffff, 0x1fffe, 0x0, 0x0},
  {0x1ce0, 0x1ce0, 0x1ce0, 0x1c00, 0x1c00, 0x39cff, 0x39cff, 0x39cff, 0x0, 0x0, 0x3fce7, 0x3fce7, 0x3fce7, 0xe0, 0xe0, 0x1ce0, 0x1ce0, 0x1ce0},
  {0xfc0, 0x3ff0, 0x7ff8, 0xfffc, 0x1fffe, 0x1c7fe, 0x3c1ff, 0x3cc7f, 0x3c60f, 0x3e11f, 0x3e0ff, 0x3e07f, 0x1e37e, 0x1fffe, 0xfffc, 0x7ff8, 0x3ff0, 0xfc0},
  {0x780, 0x2fd0, 0x6018, 0xc78c, 0x19fe6, 0x3ff0, 0x13ff2, 0x37ffb, 0x37ffb, 0x37ffb, 0x37ffb, 0x13ffa, 0x3ff8, 0x19ffe, 0xc7fc, 0x6018, 0x2fd0, 0x780},
  {0x7ff8, 0x1fffe, 0x1c00e, 0x38007, 0x33003, 0x32783, 0x30fc3, 0x31863, 0x31863, 0x31863, 0x31863, 0x30fc3, 0x30783, 0x30003, 0x38007, 0x1c00e, 0x1fffe, 0x7ff8},
  {0x0, 0x0, 0x0, 0x3cf0, 0x7ff8, 0xfffc, 0xfffc, 0x1e79e, 0x1c30e, 0x1c30e, 0x1e79e, 0x3ffff, 0x3ffff, 0x3ffff, 0x1e01e, 0x4008, 0x0, 0x0},
#else
  {0x0, 0x7f8, 0xffc, 0x1ffe, 0x3fff, 0x3fff, 0x3fff, 0x3fff, 0x1ffe, 0x1ffe, 0x7fc, 0x1fc, 0xc, 0x0},
  {0x3e0, 0x7f8, 0xc0c, 0x1836, 0x3032, 0x3033, 0x3063, 0x30c3, 0x37c3, 0x1706, 0x1806, 0xe1f, 0x7ff, 0xc3},
  {0x3f0, 0xffc, 0x1ffe, 0x1ffe, 0x33df, 0x398f, 0x3c27, 0x3e73, 0x3fff, 0x1ffe, 0xffc, 0x7fc, 0x1c, 0x4},
  {0x0, 0x0, 0x3fff, 0x2ffd, 0x33f3, 0x39e7, 0x3ccf, 0x3e1f, 0x3f3f, 0x3fff, 0x3fff, 0x3fff, 0x0, 0x0},
  {0x330, 0x330, 0x300, 0x300, 0x333f, 0x333f, 0x0, 0x0, 0x3f33, 0x3f33, 0x30, 0x30, 0x330, 0x330},
  {0x3f0, 0x7f8, 0xffc, 0x1ffe, 0x38ff, 0x383f, 0x380f, 0x3c0f, 0x3c1f, 0x3cdf, 0x1dfe, 0xffc, 0x7f8, 0x3f0},
  {0x3f0, 0x618, 0x804, 0x13f2, 0x37fb, 0x27f9, 0x27f9, 0x27f9, 0x27f9, 0x37fb, 0x13fe, 0x80c, 0x618, 0x3f0},
  {0xffc, 0x1ffe, 0x3807, 0x3403, 0x31e3, 0x3333, 0x3213, 0x3213, 0x3333, 0x31e3, 0x3003, 0x3807, 0x1ffe, 0xffc},
  {0x0, 0x0, 0x738, 0xffc, 0xffc, 0x1ffe, 0x1cce, 0x1cce, 0x3fff, 0x3fff, 0x3fff, 0xc0c, 0x0, 0x0},
#endif
};

static const struct { const char *service, *name; uint8_t icon; } APPS[] = {
  {"imessage", "iMessage", BUBBLE}, {"whatsapp", "WhatsApp", WHATSAPP}, {"messenger", "Messenger", MESSENGER},
  {"gmail", "Gmail", GMAIL}, {"slack", "Slack", SLACK}, {"telegram", "Telegram", TELEGRAM},
  {"signal", "Signal", SIGNAL}, {"instagram", "Instagram", INSTAGRAM}, {"discord", "Discord", DISCORD},
  {"demo", "Demo", BUBBLE}, {"test", "Test", BUBBLE},
};

const char *service_name(const char *service) {
  for (unsigned i = 0; i < ARRAY_LENGTH(APPS); i++) {
    if (!strcmp(service, APPS[i].service)) return APPS[i].name;
  }
  return service;
}

GColor service_color(const char *service) {
  if (MONO) return g_look.fore;
  bool dark = gcolor_equal(g_look.back, GColorBlack);  // Where the deepest colours would hardly show.
  if (!strcmp(service, "imessage")) return GColorIslamicGreen;
  if (!strcmp(service, "whatsapp")) return GColorJaegerGreen;
  if (!strcmp(service, "messenger")) return GColorBlueMoon;
  if (!strcmp(service, "slack")) return dark ? GColorPurpureus : GColorPurple;
  if (!strcmp(service, "telegram")) return GColorVividCerulean;
  if (!strcmp(service, "signal")) return dark ? GColorLavenderIndigo : GColorElectricUltramarine;
  if (!strcmp(service, "instagram")) return dark ? GColorFashionMagenta : GColorJazzberryJam;
  if (!strcmp(service, "discord")) return GColorVeryLightBlue;
  // Only where somebody asked for the apps' colours, as it's close to the one for errors.
  if (!strcmp(service, "gmail") && g_look.style & STYLE_COLOR) return GColorRed;
  return g_look.chosen;
}

static void draw_icon(GContext *ctx, const char *service, GPoint at, GColor color) {
  int icon = BUBBLE;
  for (unsigned i = 0; i < ARRAY_LENGTH(APPS); i++) {
    if (!strcmp(service, APPS[i].service)) icon = APPS[i].icon;
  }
  graphics_context_set_fill_color(ctx, color);
  for (int y = 0; y < ICON; y++) {
    uint32_t row = ICONS[icon][y];
    for (int x = 0; x < ICON; x++) {
      int from = x;
      while (x < ICON && row >> x & 1) x++;
      if (x > from) graphics_fill_rect(ctx, GRect(at.x + from, at.y + y, x - from, 1), 0, GCornerNone);
    }
  }
}

void draw_app(GContext *ctx, const char *service, const char *age, int shows, GFont font, GRect box, GTextAlignment align,
              GColor text, GColor icon) {
  char words[40];
  bool named = shows & STYLE_NAME;
  snprintf(words, sizeof(words), "%s%s%s", named ? service_name(service) : "", named && age[0] ? " · " : "", age);
  if (shows & STYLE_ICON) {
    int gap = words[0] ? ICON + 5 : ICON;
    if (align == GTextAlignmentCenter) {
      int width = gap + graphics_text_layout_get_content_size(words, font, box, GTextOverflowModeTrailingEllipsis, align).w;
      box.origin.x += (box.size.w - width) / 2;
      box.size.w = width + 2;
    }
    draw_icon(ctx, service, GPoint(box.origin.x, box.origin.y + FIT(4, 4, 3)), icon);
    box.origin.x += gap;
    box.size.w -= gap;
    align = GTextAlignmentLeft;
  }
  graphics_context_set_text_color(ctx, text);
  graphics_draw_text(ctx, words, font, box, GTextOverflowModeTrailingEllipsis, align, NULL);
}
