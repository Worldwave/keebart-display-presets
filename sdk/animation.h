#pragma once
#include <stdint.h>

// Zero means wait for an event. Input and status updates always redraw immediately.
static inline uint32_t kb_frame_delay(uint32_t idle_ms) {
#if defined(KB_ANIMATION_BALANCED)
    return idle_ms < 10000u ? 100u : idle_ms < 60000u ? 500u : 0u;
#else
    (void)idle_ms;
#if defined(KB_ANIMATION_SMOOTH)
    return 33u;
#elif defined(KB_ANIMATION_ALWAYS)
    return 100u;
#else
    return 0u;
#endif
#endif
}
