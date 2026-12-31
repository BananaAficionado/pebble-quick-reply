#pragma once
#include <pebble.h>

// An answer from the phone: rows of text fields.
//   threads:  id, service, name, preview, age, unread, can reply
//   messages: from me, who, text, age, note about a photo, the first photo's number and
//             how many there are, such as "12/3", or "" if they aren't to be shown
//   popup:    id, service, name, text, age, can reply, older than what's showing,
//             note about a photo, how many are unread in that chat, what to show instead of the text
//             until somebody asks for it, the photos as above. Numbered even without any, as that tells
//             one message from another.
//   described: a popup again, now saying what its photo shows
//   thumb:    a photo's number. The picture itself comes beside it, unless there's none to be had. The watch asks for each
//             with "photo" and its number.
//   suggest and canned: text
//   look:     1 for dark, accent colour as a number, STYLE_ bits as a number, seconds until a message
//             nobody touches closes (0 for never).
//             A second row has the apps in the order their groups go, if somebody chose one.
#define MAX_ROWS 15
#define MAX_FIELDS 11
#define ID_SIZE 32

typedef struct {
  char *buffer;
  int count;
  const char *cell[MAX_ROWS][MAX_FIELDS];
} Table;  // Over 500 bytes, and Time has only 2 KB of stack: never make one a local variable.

void table_parse(Table *table, const char *data);
void table_free(Table *table);

typedef void (*CommHandler)(const char *cmd, uint32_t seq, const char *id, const char *data,
                            const char *error);
typedef void (*ThumbHandler)(const char *id, const char *number, const uint8_t *png, size_t size);

void comm_init(CommHandler handler, ThumbHandler thumb_handler);
// Queues a request and returns its number, or 0 if it can't be sent.
uint32_t comm_request(const char *cmd, const char *id, const char *text);
