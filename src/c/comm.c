#include "comm.h"

#define QUEUE_SIZE 6
#define MAX_TRIES 3

typedef struct {
  uint32_t seq;
  char cmd[12];
  char id[ID_SIZE];
  char *text;
} Request;

static CommHandler s_handler;
static ThumbHandler s_thumb_handler;
static Request s_queue[QUEUE_SIZE];
static int s_queued;
static int s_tries;
static uint32_t s_seq;

void table_free(Table *table) {
  free(table->buffer);
  memset(table, 0, sizeof(*table));
}

void table_parse(Table *table, const char *data) {
  table_free(table);
  if (!data[0]) return;
  size_t size = strlen(data) + 1;
  table->buffer = malloc(size);
  if (!table->buffer) return;
  memcpy(table->buffer, data, size);
  for (int r = 0; r < MAX_ROWS; r++) {
    for (int f = 0; f < MAX_FIELDS; f++) table->cell[r][f] = "";
  }
  int field = 0;
  table->count = 1;
  table->cell[0][0] = table->buffer;
  for (char *c = table->buffer; *c; c++) {
    if (*c == '\x1e') {
      *c = 0;
      if (table->count == MAX_ROWS) return;
      field = 0;
      table->cell[table->count++][0] = c + 1;
    } else if (*c == '\x1f') {
      *c = 0;
      if (++field < MAX_FIELDS) table->cell[table->count - 1][field] = c + 1;
    }
  }
}

static void send_next(void *unused) {
  if (!s_queued) return;
  DictionaryIterator *out;
  if (app_message_outbox_begin(&out) != APP_MSG_OK) {
    app_timer_register(200, send_next, NULL);
    return;
  }
  Request *r = &s_queue[0];
  dict_write_cstring(out, MESSAGE_KEY_CMD, r->cmd);
  dict_write_uint32(out, MESSAGE_KEY_SEQ, r->seq);
  dict_write_cstring(out, MESSAGE_KEY_ID, r->id);
  if (r->text) dict_write_cstring(out, MESSAGE_KEY_TEXT, r->text);
  app_message_outbox_send();
}

static void drop_first(void) {
  free(s_queue[0].text);
  s_queued--;
  memmove(&s_queue[0], &s_queue[1], s_queued * sizeof(Request));
  s_tries = 0;
  send_next(NULL);
}

static void on_sent(DictionaryIterator *iter, void *context) {
  drop_first();
}

static void on_failed(DictionaryIterator *iter, AppMessageResult reason, void *context) {
  if (++s_tries < MAX_TRIES) {
    app_timer_register(400, send_next, NULL);
    return;
  }
  Request failed = s_queue[0];
  bool is_reply = !strcmp(failed.cmd, "reply");
  s_handler(failed.cmd, failed.seq, failed.id, NULL,
            is_reply ? "May not have sent. Check your phone." : "Phone not connected");
  drop_first();
}

static const char *text_of(DictionaryIterator *in, uint32_t key) {
  Tuple *t = dict_find(in, key);
  return t && t->type == TUPLE_CSTRING ? t->value->cstring : NULL;
}

static void on_received(DictionaryIterator *in, void *context) {
  const char *cmd = text_of(in, MESSAGE_KEY_CMD);
  const char *id = text_of(in, MESSAGE_KEY_ID);
  Tuple *seq = dict_find(in, MESSAGE_KEY_SEQ);
  if (!cmd || !seq) return;
  const char *data = text_of(in, MESSAGE_KEY_DATA);
  Tuple *image = dict_find(in, MESSAGE_KEY_IMAGE);
  if (image) {
    if (image->type == TUPLE_BYTE_ARRAY && data) s_thumb_handler(id ? id : "", data, image->value->data, image->length);
    return;
  }
  s_handler(cmd, seq->value->uint32, id ? id : "", data ? data : "",
            text_of(in, MESSAGE_KEY_ERROR));
}

void comm_init(CommHandler handler, ThumbHandler thumb_handler) {
  s_handler = handler;
  s_thumb_handler = thumb_handler;
  // Starts at the clock so a number is never used twice, even across launches.
  s_seq = time(NULL);
  app_message_register_inbox_received(on_received);
  app_message_register_outbox_sent(on_sent);
  app_message_register_outbox_failed(on_failed);
  app_message_open(app_message_inbox_size_maximum(), 1024);
}

uint32_t comm_request(const char *cmd, const char *id, const char *text) {
  if (s_queued == QUEUE_SIZE) return 0;
  Request *r = &s_queue[s_queued];
  memset(r, 0, sizeof(*r));
  if (text) {
    r->text = malloc(strlen(text) + 1);
    if (!r->text) return 0;
    strcpy(r->text, text);
  }
  strncpy(r->cmd, cmd, sizeof(r->cmd) - 1);
  strncpy(r->id, id, sizeof(r->id) - 1);
  r->seq = ++s_seq;
  uint32_t seq = r->seq;
  if (++s_queued == 1) send_next(NULL);
  return seq;
}
