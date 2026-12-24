#include "ui.h"

// The last few small pictures, by the number the phone gave each. Older ones make room.
#define KEPT 3

static struct {
  char number[12];
  GBitmap *bitmap;
} s_kept[KEPT];
static int s_next;

static void drop(int i) {
  if (s_kept[i].bitmap) gbitmap_destroy(s_kept[i].bitmap);
  s_kept[i].bitmap = NULL;
}

void thumbs_clear(void) {
  for (int i = 0; i < KEPT; i++) drop(i);
}

bool thumbs_add(const char *number, const uint8_t *png, size_t size) {
  drop(s_next);
  GBitmap *bitmap = gbitmap_create_from_png_data(png, size);
  if (!bitmap) return false;  // Most likely no room. The words are still there.
  snprintf(s_kept[s_next].number, sizeof(s_kept[s_next].number), "%s", number);
  s_kept[s_next].bitmap = bitmap;
  s_next = (s_next + 1) % KEPT;
  return true;
}

GBitmap *thumbs_get(const char *number) {
  for (int i = 0; number[0] && i < KEPT; i++) {
    if (s_kept[i].bitmap && !strcmp(s_kept[i].number, number)) return s_kept[i].bitmap;
  }
  return NULL;
}
