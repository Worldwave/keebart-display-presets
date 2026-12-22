"""A renderer owns its cadence. Only modify the disposable creator build."""

import re
from pathlib import Path

SDK = Path(__file__).resolve().parent / "sdk"


def animation_mode(path, display=None):
    modes = re.findall(r"^[ \t]*//[ \t]*Animation:(.*)$", path.read_text(), re.M)
    if not modes:
        return "events" if (display or path.parent.name) == "sharp_mip" else "legacy"
    if len(modes) != 1 or modes[0].strip() not in ("events", "balanced", "always", "smooth", "smooth right"):
        raise ValueError(f"{path}: use one // Animation: events, balanced, always, smooth or smooth right")
    return modes[0].strip()


def replace_once(text, anchor, update):
    if text.count(anchor) != 1:
        raise ValueError(f"Unknown display lifecycle at {anchor}")
    return text.replace(anchor, update)


def animation_sources(source, common, wireless, mode):
    # Existing designs without a directive retain the original firmware cadence.
    if mode == "legacy" or (wireless and mode == "events"):
        return {}
    # The left half draws studio_status.c. In a "smooth right" design it is still, and waits for events.
    mode, _, only_right = mode.partition(" ")
    policy = f"#define KB_ANIMATION_{mode.upper()}\n" + (SDK / "animation.h").read_text().replace(
        "#pragma once", ""
    )
    if not wireless:
        path = common / "physical/oled_render.inc"
        text = replace_once(
            path.read_text(),
            "bool state_changed = !g_frame_rendered ||",
            "bool state_changed = !g_frame_rendered || g_display.wpm != g_rendered_state.wpm ||",
        )
        text = replace_once(
            text,
            "if (!state_changed && timer_elapsed32(g_last_frame_ms) < 50u)",
            "uint32_t delay = kb_frame_delay(timer_elapsed32(g_last_press_ms));\n"
            "    if (!state_changed && (!delay || timer_elapsed32(g_last_frame_ms) < delay))",
        )
        return {path: policy + text}
    widgets = source / "boards/shields/sharp_mip/widgets"
    files = {}
    for widget in ("studio_peripheral_status.c",) if only_right else ("studio_status.c", "studio_peripheral_status.c"):
        path = widgets / widget
        anchor = "static void studio_splash_end_fn("
        text = replace_once(
            path.read_text(), anchor, policy + (SDK / "mip_animation.inc").read_text() + anchor
        )
        anchor = "studio_splash_active = false;\n    studio_mip_flush();"
        files[path] = replace_once(
            text,
            anchor,
            anchor + """
    atomic_set(&kb_last_input, k_uptime_get_32());
    k_work_reschedule_for_queue(zmk_display_work_q(), &kb_frame_work, K_MSEC(100));""",
        )
    return files
