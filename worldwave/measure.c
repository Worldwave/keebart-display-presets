/* The display design with one entry point per part, for measure.py. */
#include "preset.c"

/* The compiler may call these. The empty statement keeps it from turning the loops into calls of themselves. */
void *memset(void *to, int value, __SIZE_TYPE__ n) {
    for (uint8_t *p = to; n; n--) {
        *p++ = (uint8_t)value;
        __asm__("");
    }
    return to;
}
void *memcpy(void *to, const void *from, __SIZE_TYPE__ n) {
    const uint8_t *q = from;
    for (uint8_t *p = to; n; n--) {
        *p++ = *q++;
        __asm__("");
    }
    return to;
}

static uint8_t fb[KSM_FB_BYTES];
static ksm_state_t state;
static ww_pose_t pose;

/* scene: 0 = at rest, 1 = typing at 100 WPM, 2 = the same during a nova. `step` picks a moment. */
void set_up(int scene, int step) {
    state = (ksm_state_t){.central_battery = 92, .peripheral_battery = 84, .peripheral_connected = 1,
                          .transport = KSM_TRANSPORT_BLE, .profiles_connected = 1, .profiles_bonded = 7,
                          .layer_name = "BASE", .last_key = "A", .now_ms = 20000 + (uint32_t)step * 377};
    if (scene) {
        state.wpm = 100;
        motion.key_ms = state.now_ms;
        motion.skip = 3 * 256;
        sky.glow = 65536;
    }
    motion.last_ms = motion.timed_ms = sky.last_ms = state.now_ms - FRAME_MS;
    sky.key_ms = motion.key_ms;
    sky.nova = scene == 2;
    sky.star = NOVA_STARS[step & 1];
    sky.nova_ms = state.now_ms - 300 - (uint32_t)step * 377 % 3000;
    pose = advance(state.now_ms);
    ww_render(&frame, &pose);
    motion.last_ms -= FRAME_MS;
    motion.timed_ms -= FRAME_MS;
}

void frame_right(void) { ksm_preset_render_right(fb, &state); }
void frame_left(void) { ksm_preset_render_left(fb, &state); }

void part_motion(void) { pose = advance(state.now_ms), advance_sky(&state); }
void part_nebula(void) { draw_nebula(fb, state.now_ms, 61); }
void part_stars(void) { draw_stars(fb, state.now_ms); }
void part_margin(void) { draw_margin(fb, 61); }
void part_symbol_shape(void) { ww_render(&frame, &pose); }
void part_symbol_copy(void) { draw_symbol(fb, (KSM_WIDTH - WW_SIZE) / 2, 64); }
void part_invert(void) { invert(fb); }
void part_clear(void) { ksm_clear(fb); }
void part_battery_and_link(void) {
    draw_bold_battery(fb, 4, 4, state.peripheral_battery, state.peripheral_charging);
    ksm_blit_mask(fb, 51, 4, 13, 11, KSM_ICON_WIFI_13X11, 1);
}
