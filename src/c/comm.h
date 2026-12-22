#pragma once
#include <pebble.h>

// An answer from the phone: rows of text fields.
//   threads:  id, service, name, preview, age, unread, can reply
//   messages: from me, who, text, age
//   popup:    id, service, name, text, age, can reply, older than what's showing
//   suggest and canned: text
//   look:     1 for dark, accent colour as a number
#define MAX_ROWS 15
#define MAX_FIELDS 7
#define ID_SIZE 32

typedef struct {
  char *buffer;
  int count;
  const char *cell[MAX_ROWS][MAX_FIELDS];
} Table;

void table_parse(Table *table, const char *data);
void table_free(Table *table);

typedef void (*CommHandler)(const char *cmd, uint32_t seq, const char *id, const char *data,
                            const char *error);

void comm_init(CommHandler handler);
// Queues a request and returns its number, or 0 if it can't be sent.
uint32_t comm_request(const char *cmd, const char *id, const char *text);
