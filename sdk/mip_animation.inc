#include <zmk/activity.h>
#include <zmk/events/activity_state_changed.h>
#include <zmk/events/position_state_changed.h>

extern bool ks_power_display_blank(void);
static atomic_t kb_last_input;
static void kb_animate(struct k_work *work);
static K_WORK_DELAYABLE_DEFINE(kb_frame_work, kb_animate);

#ifdef KB_ANIMATION_SMOOTH
static void kb_draw_key(struct k_work *work);
static K_WORK_DEFINE(kb_key_work, kb_draw_key);
static uint32_t kb_due; // when the next regular frame should start

// The extra frame for a key press. It leaves the regular frames alone, so typing does not disturb their rhythm.
static void kb_draw_key(struct k_work *work) {
    (void)work;
    enum zmk_activity_state activity = zmk_activity_get_state();
    if (studio_splash_active || activity == ZMK_ACTIVITY_SLEEP ||
        (activity == ZMK_ACTIVITY_IDLE && ks_power_display_blank())) return;
    studio_mip_flush();
}
#endif

static void kb_animate(struct k_work *work) {
    (void)work;
    enum zmk_activity_state activity = zmk_activity_get_state();
    if (studio_splash_active || activity == ZMK_ACTIVITY_SLEEP ||
        (activity == ZMK_ACTIVITY_IDLE && ks_power_display_blank())) return;
    uint32_t delay = kb_frame_delay(k_uptime_get_32() - (uint32_t)atomic_get(&kb_last_input));
    if (!delay) return;
#ifdef KB_ANIMATION_SMOOTH
    // Count from when this frame was due, not from when it is done, or 30 fps would drift well below target.
    uint32_t now = k_uptime_get_32();
    if (now - kb_due > 2u * delay) kb_due = now; // the first frame, or one after a pause
    kb_due += delay;
    studio_mip_flush();
    int32_t wait = (int32_t)(kb_due - k_uptime_get_32());
    delay = wait > 0 ? (uint32_t)wait : 1u;
#else
    studio_mip_flush();
#endif
    k_work_schedule_for_queue(zmk_display_work_q(), &kb_frame_work, K_MSEC(delay));
}

static int kb_animation_event(const zmk_event_t *eh) {
    if (!zmk_display_is_initialized()) return ZMK_EV_EVENT_BUBBLE;
    const struct zmk_activity_state_changed *activity = as_zmk_activity_state_changed(eh);
    if (activity && activity->state != ZMK_ACTIVITY_ACTIVE) return ZMK_EV_EVENT_BUBBLE;
    const struct zmk_position_state_changed *key = as_zmk_position_state_changed(eh);
    if (key && !key->state) return ZMK_EV_EVENT_BUBBLE;
    uint32_t now = k_uptime_get_32();
    uint32_t last = (uint32_t)atomic_set(&kb_last_input, now);
#ifdef KB_ANIMATION_SMOOTH
    if (key && k_work_delayable_is_pending(&kb_frame_work)) {
        k_work_submit_to_queue(zmk_display_work_q(), &kb_key_work);
        return ZMK_EV_EVENT_BUBBLE;
    }
#endif
    // Never push an already running animation back on each keypress.
    if (!key || kb_frame_delay(now - last) != 100u || !k_work_delayable_is_pending(&kb_frame_work)) {
        k_work_reschedule_for_queue(zmk_display_work_q(), &kb_frame_work, K_NO_WAIT);
    }
    return ZMK_EV_EVENT_BUBBLE;
}

ZMK_LISTENER(kb_animation, kb_animation_event);
ZMK_SUBSCRIPTION(kb_animation, zmk_activity_state_changed);
#if defined(KB_ANIMATION_BALANCED) || defined(KB_ANIMATION_SMOOTH)
ZMK_SUBSCRIPTION(kb_animation, zmk_position_state_changed);
#endif
