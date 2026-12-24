#include "fx.h"

static int ease(Ease kind, int t) {
  int left = 1000 - t;
  switch (kind) {
    case Linear: return t;
    case EaseIn: return t * t / 1000 * t / 1000;
    case EaseOut: return 1000 - left * left / 1000 * left / 1000;
    default: {
      // 1 - 2.7(1-t)^3 + 1.7(1-t)^2: overshoots by a tenth, then settles.
      int square = left * left / 1000, cube = square * left / 1000;
      return 1000 - (27 * cube - 17 * square) / 10;
    }
  }
}

static void update(Animation *animation, const AnimationProgress progress) {
  Fx *fx = animation_get_context(animation);
  fx->step(ease(fx->ease, (int)((int64_t)progress * 1000 / ANIMATION_NORMALIZED_MAX)));
}

static void stopped(Animation *animation, bool finished, void *context) {
  Fx *fx = context;
  if (fx->animation == animation) fx->animation = NULL;
  if (finished && fx->done) fx->done();
}

static const AnimationImplementation s_implementation = {.update = update};

void fx_stop(Fx *fx) {
  Animation *animation = fx->animation;
  fx->animation = NULL;
  if (animation) animation_unschedule(animation);
}

void fx_start(Fx *fx, int ms, Ease kind, FxStep step, FxDone done) {
  fx_stop(fx);
  fx->step = step;
  fx->done = done;
  fx->ease = kind;
  fx->animation = animation_create();
  animation_set_duration(fx->animation, ms * FX_SLOW);
  animation_set_curve(fx->animation, AnimationCurveLinear);
  animation_set_implementation(fx->animation, &s_implementation);
  animation_set_handlers(fx->animation, (AnimationHandlers){.stopped = stopped}, fx);
  step(0);
  animation_schedule(fx->animation);
}

int fx_clock(void) {
  static uint32_t last;
  static int total;
  time_t now;
  uint16_t ms;
  time_ms(&now, &ms);
  uint32_t wall = (uint32_t)now * 1000 + ms;
  int step = (int)(wall - last);
  // The seconds and milliseconds don't always turn over together, which looks like a second back and then forward again.
  // The phone can set the time too.
  if (step < 0 || step > 1000) step = 30;
  last = wall;
  total += step;
  return total / FX_SLOW;
}

void fx_dots(GContext *ctx, GPoint center, GColor color, int phase) {
  static const int8_t lift[] = {0, 3, 5, 3, 0, 0, 0, 0};
  graphics_context_set_fill_color(ctx, color);
  for (int i = 0; i < 3; i++) {
    int age = phase - 1 - i * 2;  // Each dot's own clock, two steps behind the one before.
    if (age < 0) return;
    graphics_fill_circle(ctx, GPoint(center.x + (i - 1) * 11, center.y + 1 - lift[age % 8]), age ? 3 : 2);
  }
}
