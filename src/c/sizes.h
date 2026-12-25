#pragma once
#include <pebble.h>

// Everything that depends on the shape and size of the screen.
//   ROUND: Round 2, 260 x 260.   Otherwise SMALL: Time and Pebble 2 Duo, 144 x 168.   Else: Time 2, 200 x 228.
#if defined(PBL_ROUND)
#define FIT(round, large, small) (round)
#elif PBL_DISPLAY_WIDTH < 200
#define FIT(round, large, small) (small)
#else
#define FIT(round, large, small) (large)
#endif

// Text sizes, from message names down to small print.
#define FONT_NAME FIT(FONT_KEY_GOTHIC_28_BOLD, FONT_KEY_GOTHIC_28_BOLD, FONT_KEY_GOTHIC_24_BOLD)
#define FONT_BODY FIT(FONT_KEY_GOTHIC_24, FONT_KEY_GOTHIC_24, FONT_KEY_GOTHIC_18)
#define FONT_BODY_BOLD FIT(FONT_KEY_GOTHIC_24_BOLD, FONT_KEY_GOTHIC_24_BOLD, FONT_KEY_GOTHIC_18_BOLD)
#define FONT_SMALL FIT(FONT_KEY_GOTHIC_18, FONT_KEY_GOTHIC_18, FONT_KEY_GOTHIC_14)
#define FONT_SMALL_BOLD FIT(FONT_KEY_GOTHIC_18_BOLD, FONT_KEY_GOTHIC_18_BOLD, FONT_KEY_GOTHIC_14_BOLD)

// Square screens read from the left; round ones have the most room in the middle.
#define TEXT_ALIGN FIT(GTextAlignmentCenter, GTextAlignmentLeft, GTextAlignmentLeft)
// Space beside text that stands alone on the screen.
#define EDGE FIT(34, 16, 10)
