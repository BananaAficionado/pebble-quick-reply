#pragma once
#include <pebble.h>

// Multiplies every duration. Raise it to look at the frames one by one.
#ifndef FX_SLOW
#define FX_SLOW 1
#endif

typedef enum { EaseOutBack, EaseOut, EaseIn, Linear } Ease;

// How far along an animation is: 0 to 1000, past 1000 and back for EaseOutBack.
typedef void (*FxStep)(int p);
typedef void (*FxDone)(void);

// One slot runs one animation: starting another replaces it, and `done` is only called when it
// ran to the end.
typedef struct {
  Animation *animation;
  FxStep step;
  FxDone done;
  Ease ease;
} Fx;

void fx_start(Fx *fx, int ms, Ease ease, FxStep step, FxDone done);
void fx_stop(Fx *fx);

static inline int fx_mix(int from, int to, int p) { return from + (to - from) * p / 1000; }

// Milliseconds that only ever go up, for what goes on until something arrives. Only differences mean anything, and only
// while it's asked at least once a second.
int fx_clock(void);
// How long to leave between frames when the last one took `cost` to draw. A slow watch then shows fewer of them, and
// always has time left for its buttons and messages.
#define FX_FRAME_MS(cost) (30 + (cost))

// Three dots that pop in one after another, then bob in turn. Call again with the next phase about
// every 90 ms. The first dot comes at phase 1, and nothing is drawn before it.
void fx_dots(GContext *ctx, GPoint center, GColor color, int phase);
#define FX_DOTS_MS 90
