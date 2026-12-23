// Animation: smooth
/* Keebart Worldwave, Sharp MiP 68x160.
 *
 * Left:  active layer, modifiers, locks, last key and wireless status. The layout and its drawing code come from
 *        Keebart Horizon.
 * Right: battery and split link above the pixel art Worldwave symbol, in front of the Orion Nebula and stars. It plays a loop
 *        at 30 frames per second. Every key press skips frames of that loop for a moment, and quick presses add up.
 *        Fast typing sends waves of light through the nebula, and at about 100 WPM a star can turn into a nova.
 */
#include "mip_canvas.h"

/* The firmware is compiled for size. The loops over all pixels are worth compiling for speed. */
#if defined(__GNUC__) && !defined(__clang__)
#define FAST __attribute__((optimize("O2")))
#else
#define FAST
#endif
#define WW_FAST FAST
#define WW_WIDE_GAP 1

#include "ww_pixel.h"
#include "ww_nebula.h"
#include "ww_font7.h"

#define DARK 1 /* 1 = bright symbol on a dark screen, 0 = dark ink on the silver screen */

/* The loop: degrees per second at rest, negative = clockwise around the pole. */
#define SPEED_CLOUD (-6)
#define SPEED_BASS 30 /* a peak crosses the front of the planet, 180 degrees, in 6 seconds */
#define SPEED_SUPERSAW (-40)
#define FRAME_MS 33
#define KEY_MS 24 /* a redraw this soon after the last timed one is a key press */
#define LOOP_FRAMES 1800 /* 60 seconds at 30 frames per second, after which all layers are back at the start */

/* Key bursts: frames of the loop skipped per frame shown. The Supersaw moves 4/3 degrees per loop frame and repeats every
 * 20 degrees, so skipping more than about 6 at once would make it seem to turn backwards. */
#define SKIP_PER_KEY 2
#define SKIP_MAX 5
#define FADE_MS 200 /* the skipping falls to about a third in this time */
#define SWELL 128   /* added to the height of both waves at SKIP_MAX, 256 = as drawn */

/* The symbol floats up and down, and the shading of the nebula rises and falls with it. */
#define BOB_FRAMES 180 /* one time up and down: 6 seconds, as long as a Bass peak takes to cross the front */
#define BOB_PIXELS 4   /* how far it moves up, and how far down */
#define BOB_TYPING 2   /* key bursts speed it up too, by 1/2 of what they add to the rotation */
#define BOB_TONES 2    /* how much lighter and darker the nebula gets, fixed by SHIFTS in nebula.py */

/* Nebula: brightness is counted in the tones of ww_nebula.h, in 1/256 where noted. */
#define GLOW_FROM_WPM 50 /* the waves start here and are at their full height at GLOW_FULL_WPM */
#define GLOW_FULL_WPM 100
#define GLOW_MS 700       /* the waves follow the typing speed within about this time */
#define GLOW_TONES 6      /* height of the waves */
#define TYPING_MS 2500    /* without a key press for this long, the waves die down */
#define NOVA_WPM 95       /* a nova is possible from this typing speed */
#define NOVA_CHANCE 85    /* of 256, once per second */
#define NOVA_MS 3600      /* how long a nova lasts */
#define CORONA_FROM_MS 130 /* its star is a bright cross until here, then a white corona around a black center */
#define CORONA_TO_MS 1900 /* until here, then the corona closes */
#define FLARE_MS 2200     /* and the star is as before */
#define NOVA_PAUSE_MS 5000 /* the shortest time between two novas */
#define NOVA_RADIUS 84    /* how far it reaches, in pixels */
#define NOVA_TONES 11     /* brightness at the start */

/* The picture is one string of bits, row after row, and 4 bytes can be changed at once. The compiler turns these copies into
 * single instructions. */
static uint32_t get32(const uint8_t *p) {
    uint32_t v;
    __builtin_memcpy(&v, p, 4);
    return v;
}

static void put32(uint8_t *p, uint32_t v) {
    __builtin_memcpy(p, &v, 4);
}

static void invert(uint8_t fb[KSM_FB_BYTES]) {
    for (uint32_t i = 0; i < KSM_FB_BYTES; i += 4) put32(fb + i, ~get32(fb + i));
}

/* 9x9 / 9x7 modifier pixel icons (MSB-first, 2 bytes per row — matches OLED Horizon) */
static const uint8_t KSM_ICON_SHIFT_9X9[18] = {
    0x08, 0x00, /* ....#.... */
    0x1c, 0x00, /* ...###... */
    0x36, 0x00, /* ..##.##.. */
    0x63, 0x00, /* .##...##. */
    0xc1, 0x80, /* ##.....## */
    0xf7, 0x80, /* ####.#### */
    0x14, 0x00, /* ...#.#... */
    0x14, 0x00, /* ...#.#... */
    0x1c, 0x00, /* ...###... */
};

static const uint8_t KSM_ICON_CTRL_9X7[14] = {
    0x08, 0x00, /* ....#.... */
    0x1c, 0x00, /* ...###... */
    0x36, 0x00, /* ..##.##.. */
    0x63, 0x00, /* .##...##. */
    0xc1, 0x80, /* ##.....## */
    0x80, 0x80, /* #.......# */
    0x00, 0x00,
};

static const uint8_t KSM_ICON_ALT_9X7[14] = {
    0xe0, 0x80, /* ###.....# */
    0x30, 0x00, /* ..##..... */
    0x18, 0x00, /* ...##.... */
    0x0c, 0x00, /* ....##... */
    0x06, 0x00, /* .....##.. */
    0x03, 0x80, /* ......### */
    0x00, 0x00,
};

static const uint8_t KSM_ICON_GUI_9X9[18] = {
    0x63, 0x00, /* .##...##. */
    0x94, 0x80, /* #..#.#..# */
    0x7f, 0x00, /* .#######. */
    0x14, 0x00, /* ...#.#... */
    0x14, 0x00, /* ...#.#... */
    0x14, 0x00, /* ...#.#... */
    0x7f, 0x00, /* .#######. */
    0x94, 0x80, /* #..#.#..# */
    0x63, 0x00, /* .##...##. */
};

/* 7x7 lock icons (1 byte per row, bits 7..1) */
static const uint8_t KSM_ICON_CAPS_7X7[7] = {
    0x10, /* ...#... */
    0x38, /* ..###.. */
    0x6c, /* .##.##. */
    0xc6, /* ##...## */
    0x28, /* ..#.#.. */
    0x38, /* ..###.. */
    0x7c, /* .#####. */
};

static const uint8_t KSM_ICON_NUM_7X7[7] = {
    0x28, /* ..#.#.. */
    0xfe, /* ####### */
    0x28, /* ..#.#.. */
    0x28, /* ..#.#.. */
    0xfe, /* ####### */
    0x28, /* ..#.#.. */
    0x00,
};

static const uint8_t KSM_ICON_SCRL_7X7[7] = {
    0x10, /* ...#... */
    0x38, /* ..###.. */
    0x7c, /* .#####. */
    0x10, /* ...#... */
    0x7c, /* .#####. */
    0x38, /* ..###.. */
    0x10, /* ...#... */
};

/* 13x11 bold wireless signal icon (MSB-first, 2 bytes per row) */
static const uint8_t KSM_ICON_WIFI_13X11[22] = {
    0x1f, 0xc0, /* ...#######... */
    0x78, 0xf0, /* .####...####. */
    0xc0, 0x18, /* ##.........## */
    0x00, 0x00, /* ............. */
    0x0f, 0x80, /* ....#####.... */
    0x38, 0xe0, /* ..###...###.. */
    0x20, 0x20, /* ..#.......#.. */
    0x00, 0x00, /* ............. */
    0x02, 0x00, /* ......#...... */
    0x07, 0x00, /* .....###..... */
    0x02, 0x00, /* ......#...... */
};

/* 13x11 bold USB trident icon (MSB-first, 2 bytes per row) */
static const uint8_t KSM_ICON_USB_13X11[22] = {
    0x00, 0x00, /* ............. */
    0x03, 0x80, /* ......###.... */
    0x07, 0x80, /* .....####.... */
    0x0c, 0x00, /* ....##....... */
    0x78, 0x20, /* .####.....#.. */
    0xff, 0xf8, /* ############# */
    0x74, 0x20, /* .###.#....#.. */
    0x03, 0x00, /* ......##..... */
    0x01, 0xe0, /* .......####.. */
    0x00, 0xc0, /* ........##... */
    0x00, 0x00, /* ............. */
};

/* 13x11 bold disconnected X icon (MSB-first, 2 bytes per row) */
static const uint8_t KSM_ICON_OFF_13X11[22] = {
    0x00, 0x00, /* ............. */
    0x30, 0x60, /* ..##.....##.. */
    0x38, 0xe0, /* ..###...###.. */
    0x1d, 0xc0, /* ...###.###... */
    0x0f, 0x80, /* ....#####.... */
    0x07, 0x00, /* .....###..... */
    0x0f, 0x80, /* ....#####.... */
    0x1d, 0xc0, /* ...###.###... */
    0x38, 0xe0, /* ..###...###.. */
    0x30, 0x60, /* ..##.....##.. */
    0x00, 0x00, /* ............. */
};

/* 13x11 open/pairing beacon icon (dashed ring + solid center dot) */
static const uint8_t KSM_ICON_OPEN_13X11[22] = {
    0x0f, 0x80, /* ....#####.... */
    0x20, 0x20, /* ..#.......#.. */
    0x40, 0x10, /* .#.........#. */
    0x00, 0x00, /* ............. */
    0x87, 0x08, /* #....###....# */
    0x87, 0x08, /* #....###....# */
    0x87, 0x08, /* #....###....# */
    0x00, 0x00, /* ............. */
    0x40, 0x10, /* .#.........#. */
    0x20, 0x20, /* ..#.......#.. */
    0x0f, 0x80, /* ....#####.... */
};

static void ksm_blit_mask(uint8_t fb[KSM_FB_BYTES], int x, int y, int w, int h,
                          const uint8_t *mask, uint8_t on) {
    int stride = (w + 7) / 8;
    for (int row = 0; row < h; row++) {
        for (int col = 0; col < w; col++) {
            uint8_t byte = mask[row * stride + (col >> 3)];
            if (byte & (0x80u >> (col & 7))) {
                ksm_px(fb, x + col, y + row, on);
            }
        }
    }
}

static void ksm_fill_rrect(uint8_t fb[KSM_FB_BYTES], int x, int y, int w, int h, int r,
                           uint8_t on) {
    for (int row = 0; row < h; row++) {
        int inset = 0;
        if (r >= 4) {
            if (row == 0 || row == h - 1) inset = 3;
            else if (row == 1 || row == h - 2) inset = 2;
            else if (row == 2 || row == h - 3) inset = 1;
        } else if (r == 3) {
            if (row == 0 || row == h - 1) inset = 2;
            else if (row == 1 || row == h - 2) inset = 1;
        } else if (r >= 1) {
            if (row == 0 || row == h - 1) inset = 1;
        }
        ksm_hline(fb, x + inset, y + row, w - 2 * inset, on);
    }
}

static void ksm_stroke_rrect(uint8_t fb[KSM_FB_BYTES], int x, int y, int w, int h, int r,
                             uint8_t on) {
    if (r <= 1 || w < 6 || h < 6) {
        ksm_round_rect(fb, x, y, w, h, on);
        return;
    }
    int x1 = x + w - 1;
    int y1 = y + h - 1;
    if (r >= 3) {
        ksm_hline(fb, x + 2, y, w - 4, on);
        ksm_hline(fb, x + 2, y1, w - 4, on);
        ksm_vline(fb, x, y + 2, h - 4, on);
        ksm_vline(fb, x1, y + 2, h - 4, on);
        ksm_px(fb, x + 1, y + 1, on);
        ksm_px(fb, x1 - 1, y + 1, on);
        ksm_px(fb, x + 1, y1 - 1, on);
        ksm_px(fb, x1 - 1, y1 - 1, on);
    } else {
        ksm_round_rect(fb, x, y, w, h, on);
    }
}

/* Minimal corner-bracket keycap outline for calm inactive modifiers / idle chip. */
static void draw_subtle_keycap(uint8_t fb[KSM_FB_BYTES], int x, int y, int w, int h) {
    int x1 = x + w - 1;
    int y1 = y + h - 1;
    ksm_hline(fb, x + 2, y, 4, 1);
    ksm_px(fb, x + 1, y + 1, 1);
    ksm_vline(fb, x, y + 2, 4, 1);
    ksm_hline(fb, x1 - 5, y, 4, 1);
    ksm_px(fb, x1 - 1, y + 1, 1);
    ksm_vline(fb, x1, y + 2, 4, 1);
    ksm_hline(fb, x + 2, y1, 4, 1);
    ksm_px(fb, x + 1, y1 - 1, 1);
    ksm_vline(fb, x, y1 - 5, 4, 1);
    ksm_hline(fb, x1 - 5, y1, 4, 1);
    ksm_px(fb, x1 - 1, y1 - 1, 1);
    ksm_vline(fb, x1, y1 - 5, 4, 1);
}

/* Text in Worldwave Pixel 2027, at most 10 pixels per letter. */
typedef struct {
    uint8_t *fb;
    int from, to; /* columns outside these stay as they are */
    uint8_t on;
} pen_t;

static void pen_px(void *to, int x, int y) {
    const pen_t *pen = to;
    if (x >= pen->from && x <= pen->to) ksm_px(pen->fb, x, y, pen->on);
}

static int text_width(const char *text) {
    return ww_font7_text(0, 0, 0, 0, text);
}

static int same_text(const char *a, const char *b) {
    while (*a && ww_font7_char(*a) == ww_font7_char(*b)) a++, b++;
    return !*a && !*b;
}

/* Keys with a symbol of their own, or with a short form of a long name. */
static const struct {
    char name[14], symbol[2], word[6]; /* no pointers: they would count as static data */
} KEYS[] = {
    {"LEFT", WW_FONT7_LEFT, "LEFT"},
    {"ARROWLEFT", WW_FONT7_LEFT, "LEFT"},
    {"LEFT ARROW", WW_FONT7_LEFT, "LEFT"},
    {"RIGHT", WW_FONT7_RIGHT, "RIGHT"},
    {"ARROWRIGHT", WW_FONT7_RIGHT, "RIGHT"},
    {"RIGHT ARROW", WW_FONT7_RIGHT, "RIGHT"},
    {"UP", WW_FONT7_UP, "UP"},
    {"ARROWUP", WW_FONT7_UP, "UP"},
    {"UP ARROW", WW_FONT7_UP, "UP"},
    {"DOWN", WW_FONT7_DOWN, "DOWN"},
    {"ARROWDOWN", WW_FONT7_DOWN, "DOWN"},
    {"DOWN ARROW", WW_FONT7_DOWN, "DOWN"},
    {"ENTER", WW_FONT7_ENTER, "ENTER"},
    {"RETURN", WW_FONT7_ENTER, "ENTER"},
    {"RET", WW_FONT7_ENTER, "ENTER"},
    {"BACKSPACE", WW_FONT7_BACKSPACE, "BKSP"},
    {"BKSP", WW_FONT7_BACKSPACE, "BKSP"},
    {"BSPC", WW_FONT7_BACKSPACE, "BKSP"},
    {"DELETE", WW_FONT7_DELETE, "DEL"},
    {"DEL", WW_FONT7_DELETE, "DEL"},
    {"TAB", WW_FONT7_TAB, "TAB"},
    {"SPACE", WW_FONT7_SPACE, "SPACE"},
    {"SPC", WW_FONT7_SPACE, "SPACE"},
    {"SHIFT", WW_FONT7_SHIFT, "SHIFT"},
    {"LSHIFT", WW_FONT7_SHIFT, "SHIFT"},
    {"RSHIFT", WW_FONT7_SHIFT, "SHIFT"},
    {"LSHFT", WW_FONT7_SHIFT, "SHIFT"},
    {"RSHFT", WW_FONT7_SHIFT, "SHIFT"},
    {"CTRL", WW_FONT7_CTRL, "CTRL"},
    {"CONTROL", WW_FONT7_CTRL, "CTRL"},
    {"LCTRL", WW_FONT7_CTRL, "CTRL"},
    {"RCTRL", WW_FONT7_CTRL, "CTRL"},
    {"ALT", WW_FONT7_ALT, "ALT"},
    {"LALT", WW_FONT7_ALT, "ALT"},
    {"RALT", WW_FONT7_ALT, "ALT"},
    {"GUI", WW_FONT7_GUI, "GUI"},
    {"LGUI", WW_FONT7_GUI, "GUI"},
    {"RGUI", WW_FONT7_GUI, "GUI"},
    {"META", WW_FONT7_GUI, "GUI"},
    {"CMD", WW_FONT7_GUI, "CMD"},
    {"WIN", WW_FONT7_GUI, "WIN"},
    {"CAPS", WW_FONT7_CAPS, "CAPS"},
    {"CAPS LOCK", WW_FONT7_CAPS, "CAPS"},
    {"CAPSLOCK", WW_FONT7_CAPS, "CAPS"},
    {"PLAY", WW_FONT7_PLAY, "PLAY"},
    {"PLAY/PAUSE", WW_FONT7_PLAY, "PLAY"},
    {"VOLUME UP", WW_FONT7_VOLUME_UP, "VOL"},
    {"VOL UP", WW_FONT7_VOLUME_UP, "VOL"},
    {"VOL+", WW_FONT7_VOLUME_UP, "VOL"},
    {"VOLUME DOWN", WW_FONT7_VOLUME_DOWN, "VOL"},
    {"VOL DOWN", WW_FONT7_VOLUME_DOWN, "VOL"},
    {"VOL-", WW_FONT7_VOLUME_DOWN, "VOL"},
    {"MUTE", WW_FONT7_MUTE, "MUTE"},
    {"ESCAPE", "", "ESC"},
    {"PAGE DOWN", "", "PGDN"},
    {"PAGEDOWN", "", "PGDN"},
    {"PAGE UP", "", "PGUP"},
    {"PAGEUP", "", "PGUP"},
    {"NUM LOCK", "", "NUMLK"},
    {"NUMLOCK", "", "NUMLK"},
    {"SCROLL LOCK", "", "SCRLK"},
    {"SCROLLLOCK", "", "SCRLK"},
    {"PRINT SCREEN", "", "PRTSC"},
    {"PRINTSCREEN", "", "PRTSC"},
    {"PRINTSCREE", "", "PRTSC"},
    {"PAUSE BREAK", "", "PAUSE"},
};
#define KEY_COUNT ((int)(sizeof(KEYS) / sizeof(KEYS[0])))

/* A line of text that slides if it does not fit. */
typedef struct {
    char text[33];
    uint32_t since_ms; /* when this text appeared */
} line_t;

#define SLIDE_HOLD_MS 1000 /* a sliding text rests this long at each end */
#define SLIDE_MS 45        /* per pixel */

/* How far a text that is `over` pixels too wide has moved to the left. It eases at both ends. */
static int slide(uint32_t ms, int over) {
    uint32_t move = (uint32_t)over * SLIDE_MS + 300, t = ms % (2 * (SLIDE_HOLD_MS + move));
    int back = t >= SLIDE_HOLD_MS + move;
    if (back) t -= SLIDE_HOLD_MS + move;
    uint32_t u = t < SLIDE_HOLD_MS ? 0 : (t - SLIDE_HOLD_MS) * 256 / move;
    int at = (int)((u * u * (768 - 2 * u) >> 16) * (uint32_t)over + 128) >> 8;
    return back ? over - at : at;
}

/* Text in the middle of a box. If it is too wide, it loses a plural S, and if that is not enough, it slides. */
static void draw_line(uint8_t fb[KSM_FB_BYTES], int box_x, int box_w, int y, line_t *line, const char *text,
                      uint32_t now, uint8_t on) {
    pen_t pen = {fb, box_x, box_x + box_w - 1, on};
    char fitted[sizeof(line->text)];
    int length = 0;
    while (length < (int)sizeof(fitted) - 1 && text[length]) {
        fitted[length] = text[length];
        length++;
    }
    fitted[length] = 0;
    if (!same_text(fitted, line->text)) {
        for (int i = 0; i <= length; i++) line->text[i] = fitted[i];
        line->since_ms = now;
    }
    int width = text_width(fitted);
    if (width > box_w && length > 3 && ww_font7_char(fitted[length - 1]) == 'S') {
        fitted[length - 1] = 0;
        int shorter = text_width(fitted);
        if (shorter <= box_w) width = shorter;
        else fitted[length - 1] = 'S';
    }
    int x = width <= box_w ? box_x + (box_w - width) / 2 : box_x - slide(now - line->since_ms, width - box_w);
    ww_font7_text(pen_px, &pen, x, y, fitted);
}

static int find_key(const char *name) {
    for (int i = 0; i < KEY_COUNT; i++) {
        if (same_text(name, KEYS[i].name)) return i;
    }
    return -1;
}

typedef struct {
    char text[33];
    int length;
} label_t;

static void add_text(label_t *to, const char *text) {
    while (*text && to->length < (int)sizeof(to->text) - 1) to->text[to->length++] = *text++;
    to->text[to->length] = 0;
}

/* The last key: symbol and name. Of a shortcut like Ctrl+S, the modifiers become symbols: ^ S. */
static label_t key_label(const char *key, int box_w) {
    label_t label = {{0}, 0};
    int shortcut = 0;
    for (;;) {
        char part[8];
        int n = 0;
        while (n < 7 && key[n] && key[n] != '+') part[n] = key[n], n++;
        part[n] = 0;
        int modifier = key[n] == '+' && key[n + 1] ? find_key(part) : -1;
        if (modifier < 0 || !KEYS[modifier].symbol[0]) break;
        add_text(&label, KEYS[modifier].symbol);
        key += n + 1;
        shortcut = 1;
    }
    if (shortcut) add_text(&label, " ");
    int known = find_key(key);
    if (known < 0) {
        add_text(&label, key);
        return label;
    }
    label_t whole = label;
    add_text(&whole, KEYS[known].symbol);
    if (KEYS[known].symbol[0]) add_text(&whole, " ");
    add_text(&whole, KEYS[known].word);
    if (text_width(whole.text) <= box_w || !KEYS[known].symbol[0]) return whole;
    add_text(&label, KEYS[known].symbol);
    return label;
}

/* Bold nice!view-proportioned battery glyph (28x11 body + 2x5 cap). */
static void draw_bold_battery(uint8_t fb[KSM_FB_BYTES], int x, int y, uint8_t level,
                              uint8_t charging) {
    const int body_w = 28;
    const int body_h = 11;
    ksm_round_rect(fb, x, y, body_w, body_h, 1);
    ksm_fill_rect(fb, x + body_w, y + 3, 2, 5, 1);

    const int inner_w = body_w - 4;
    const int inner_h = body_h - 4;
    if (level <= 100u) {
        int fill = (int)(((uint32_t)level * (uint32_t)inner_w + 50u) / 100u);
        if (level > 0u && fill == 0) fill = 1;
        if (fill > inner_w) fill = inner_w;
        if (fill > 0) {
            ksm_fill_rect(fb, x + 2, y + 2, fill, inner_h, 1);
        }
    } else {
        /* Unknown level: calm horizontal dash */
        ksm_hline(fb, x + (body_w - 6) / 2, y + body_h / 2, 6, 1);
    }

    if (charging) {
        /* Crisp 180-deg symmetric 4x7 lightning bolt with tight 1px silver halo */
        int cx = x + body_w / 2;
        int cy = y + body_h / 2;
        ksm_hline(fb, cx, cy - 3, 3, 0);
        ksm_hline(fb, cx - 1, cy - 2, 4, 0);
        ksm_hline(fb, cx - 2, cy - 1, 4, 0);
        ksm_hline(fb, cx - 2, cy, 6, 0);
        ksm_hline(fb, cx, cy + 1, 4, 0);
        ksm_hline(fb, cx - 1, cy + 2, 4, 0);
        ksm_hline(fb, cx - 1, cy + 3, 3, 0);
        ksm_px(fb, cx + 1, cy - 3, 1);
        ksm_hline(fb, cx, cy - 2, 2, 1);
        ksm_hline(fb, cx - 1, cy - 1, 2, 1);
        ksm_hline(fb, cx - 1, cy, 4, 1);
        ksm_hline(fb, cx + 1, cy + 1, 2, 1);
        ksm_hline(fb, cx, cy + 2, 2, 1);
        ksm_px(fb, cx, cy + 3, 1);
    }
}

static void draw_host_link_icon(uint8_t fb[KSM_FB_BYTES], int x, int y, const ksm_state_t *s) {
    if (s->transport == KSM_TRANSPORT_NONE) {
        ksm_blit_mask(fb, x, y, 13, 11, KSM_ICON_OFF_13X11, 1);
        return;
    }
    if (s->transport == KSM_TRANSPORT_USB) {
        ksm_blit_mask(fb, x, y, 13, 11, KSM_ICON_USB_13X11, 1);
        return;
    }
    uint8_t active_bit = (uint8_t)(1u << (s->active_profile < 5u ? s->active_profile : 0u));
    if (s->profiles_connected & active_bit) {
        ksm_blit_mask(fb, x, y, 13, 11, KSM_ICON_WIFI_13X11, 1);
    } else if (s->profiles_bonded & active_bit) {
        ksm_blit_mask(fb, x, y, 13, 11, KSM_ICON_OFF_13X11, 1);
    } else {
        ksm_blit_mask(fb, x, y, 13, 11, KSM_ICON_OPEN_13X11, 1);
    }
}

/* Crisp 17x17 (r=8) Bluetooth constellation ring, matching nice!view's iconic geometry.
 * Solid ring = connected; 8-segment dashed ring = bonded; no ring = open.
 */
static void draw_profile_ring(uint8_t fb[KSM_FB_BYTES], int cx, int cy, uint8_t dashed) {
    for (int dy = -8; dy <= 8; dy++) {
        for (int dx = -8; dx <= 8; dx++) {
            int d2 = dx * dx + dy * dy;
            if (d2 >= 56 && d2 <= 70) {
                if (dashed) {
                    int ax = dx < 0 ? -dx : dx;
                    int ay = dy < 0 ? -dy : dy;
                    /* Clean 8-segment breaks along diagonals and mid-octants */
                    if (ax == 0 || ay == 0) continue;
                    if (ax == ay || ax == ay - 1 || ay == ax - 1) continue;
                }
                ksm_px(fb, cx + dx, cy + dy, 1);
            }
        }
    }
}

static void draw_bt_constellation_node(uint8_t fb[KSM_FB_BYTES], int cx, int cy, uint8_t idx,
                                       uint8_t selected, uint8_t connected, uint8_t bonded,
                                       uint8_t is_usb) {
    char digit[2] = {(char)('1' + idx), '\0'};

    /* Outer status ring (connected = solid, bonded = dashed, open = none) */
    if (connected) {
        draw_profile_ring(fb, cx, cy, 0);
    } else if (bonded) {
        draw_profile_ring(fb, cx, cy, 1);
    }

    /* Selected: a filled disc with a dark figure over Bluetooth, or a line under the figure over USB. */
    int filled = selected && !is_usb;
    if (filled) {
        for (int dy = -6; dy <= 6; dy++) {
            for (int dx = -6; dx <= 6; dx++) {
                if (dx * dx + dy * dy <= 41) ksm_px(fb, cx + dx, cy + dy, 1);
            }
        }
    }
    /* Center what is lit of the figure: the 1 has empty columns on its left. */
    const ww_font7_glyph_t *glyph = ww_font7_glyph(digit[0]);
    int first = 0;
    while (first < glyph->width && !glyph->cols[first]) first++;
    pen_t pen = {fb, 0, (int)KSM_WIDTH - 1, !filled};
    ww_font7_text(pen_px, &pen, cx - first - (glyph->width - first) / 2, cy - 3, digit);
    if (selected && is_usb) ksm_hline(fb, cx - 1, cy + 5, 3, 1);
}

static void draw_mod_tile(uint8_t fb[KSM_FB_BYTES], int x, int y, uint8_t active,
                          const uint8_t *icon, int iw, int ih) {
    const int w = 28, h = 17;
    if (active) {
        ksm_fill_rrect(fb, x, y, w, h, 3, 1);
        ksm_blit_mask(fb, x + (w - iw) / 2, y + (h - ih) / 2, iw, ih, icon, 0);
    } else {
        draw_subtle_keycap(fb, x, y, w, h);
        ksm_blit_mask(fb, x + (w - iw) / 2, y + (h - ih) / 2, iw, ih, icon, 1);
    }
}

static void draw_lock_slot(uint8_t fb[KSM_FB_BYTES], int cx, int cy, uint8_t active,
                           uint8_t outline_only, const uint8_t *icon) {
    if (active) {
        ksm_fill_rrect(fb, cx - 8, cy - 5, 17, 11, 3, 1);
        ksm_blit_mask(fb, cx - 3, cy - 3, 7, 7, icon, 0);
    } else if (outline_only) {
        ksm_stroke_rrect(fb, cx - 8, cy - 5, 17, 11, 3, 1);
        ksm_blit_mask(fb, cx - 3, cy - 3, 7, 7, icon, 1);
    } else {
        ksm_fill_rect(fb, cx - 1, cy - 1, 2, 2, 1);
    }
}

void ksm_preset_render_left(uint8_t fb[KSM_FB_BYTES], const ksm_state_t *s) {
    ksm_clear(fb);

    /* 1. Pure-Symbol Top Power & Connectivity Header (y = 4..14) */
    draw_bold_battery(fb, 4, 4, s->central_battery, s->central_charging);
    draw_host_link_icon(fb, 51, 4, s);

    /* 2. Iconic 5-Circle Bluetooth Profile Constellation (y = 20..58) */
    static const int8_t NODES[5][2] = {
        {13, 28}, {54, 28}, {34, 39}, {13, 50}, {54, 50},
    };
    uint8_t is_usb = (s->transport == KSM_TRANSPORT_USB) ? 1u : 0u;
    uint8_t has_transport = (s->transport != KSM_TRANSPORT_NONE) ? 1u : 0u;
    for (uint8_t i = 0; i < 5u; i++) {
        uint8_t bit = (uint8_t)(1u << i);
        draw_bt_constellation_node(fb, NODES[i][0], NODES[i][1], i,
                                   has_transport && i == s->active_profile,
                                   (s->profiles_connected & bit) != 0,
                                   (s->profiles_bonded & bit) != 0, is_usb);
    }

    /* 3. Active Layer Hero Pill + Geometric Layer Pips (y = 65..87) */
    static line_t layer_line, key_line;
    ksm_fill_rrect(fb, 1, 65, 66, 17, 4, 1);
    const char *lname = s->layer_name[0] ? s->layer_name : "BASE";
    draw_line(fb, 3, 62, 70, &layer_line, lname, s->now_ms, 0);

    uint8_t base = s->layer >= 8u ? (uint8_t)(s->layer - 7u) : 0u;
    int px = 9;
    for (uint8_t i = 0; i < 8u; i++) {
        uint8_t idx = (uint8_t)(base + i);
        if (idx == s->layer) {
            ksm_fill_round_rect(fb, px, 85, 9, 3, 1);
            px += 12;
        } else {
            ksm_fill_rect(fb, px, 86, 2, 2, 1);
            px += 6;
        }
    }

    /* 4. Sculptural 2x2 Live Modifier Keycaps (y = 94..130) */
    draw_mod_tile(fb, 4, 94, (s->mods & KSM_MOD_SHIFT) != 0, KSM_ICON_SHIFT_9X9, 9, 9);
    draw_mod_tile(fb, 36, 94, (s->mods & KSM_MOD_CTRL) != 0, KSM_ICON_CTRL_9X7, 9, 7);
    draw_mod_tile(fb, 4, 114, (s->mods & KSM_MOD_ALT) != 0, KSM_ICON_ALT_9X7, 9, 7);
    draw_mod_tile(fb, 36, 114, (s->mods & KSM_MOD_GUI) != 0, KSM_ICON_GUI_9X9, 9, 9);

    /* 5. Whisper-Quiet Lock Trio (cy = 138) */
    uint8_t caps = (s->locks & KSM_LOCK_CAPS) != 0;
    uint8_t caps_word = (s->locks & KSM_LOCK_CAPS_WORD) != 0;
    uint8_t num = (s->locks & KSM_LOCK_NUM) != 0;
    uint8_t scrl = (s->locks & KSM_LOCK_SCROLL) != 0;
    draw_lock_slot(fb, 16, 138, caps, !caps && caps_word, KSM_ICON_CAPS_7X7);
    draw_lock_slot(fb, 34, 138, num, 0, KSM_ICON_NUM_7X7);
    draw_lock_slot(fb, 52, 138, scrl, 0, KSM_ICON_SCRL_7X7);

    /* 6. Minimal Last-Key Chip (y = 145..158) */
    if (s->last_key[0] != '\0') {
        ksm_stroke_rrect(fb, 1, 145, 66, 14, 3, 1);
        draw_line(fb, 3, 62, 148, &key_line, key_label(s->last_key, 62).text, s->now_ms, 1);
    } else {
        draw_subtle_keycap(fb, 1, 145, 66, 14);
        ksm_fill_rect(fb, 27, 151, 2, 2, 1);
        ksm_fill_rect(fb, 33, 151, 2, 2, 1);
        ksm_fill_rect(fb, 39, 151, 2, 2, 1);
    }
    if (DARK) invert(fb);
}

/* Right half: the symbol. */

static struct {
    uint32_t last_ms, timed_ms, key_ms; /* last redraw, last timed redraw, last key press */
    int32_t behind_ms;                  /* time not yet shown as a frame, within half a frame of 0 */
    uint32_t frame;                     /* position in the loop */
    uint32_t bob;                       /* position in the up and down movement, in 1/256 frames */
    uint32_t skip, skip_rest;           /* frames to skip per frame, and the part not yet skipped, in 1/256 */
} motion;
static ww_frame_t frame;

static uint16_t angle(int32_t speed) {
    return (uint16_t)((int32_t)motion.frame * speed * 4096 / 675); /* 65536 / (360 degrees * 30 frames) */
}

static ww_pose_t advance(uint32_t now) {
    uint32_t dt = now - motion.last_ms;
    motion.last_ms = now;
    /* The display state has no key counter, but a key press redraws the screen at once. So a redraw that comes well before
     * the next frame is due is a key press. The margin matters: a simulator on a 165 or 240 Hz screen draws a frame
     * every 29 or 30 ms, and taking those for key presses would keep the symbol at top speed. One press can cause two redraws in quick succession. */
    int extra = dt < KEY_MS && now - motion.timed_ms < KEY_MS;
    if (extra) {
        if (now - motion.key_ms > 15) {
            motion.key_ms = now;
            motion.skip += SKIP_PER_KEY * 256;
            if (motion.skip > SKIP_MAX * 256) motion.skip = SKIP_MAX * 256;
        }
    } else {
        motion.timed_ms = now;
    }
    if (dt > 500) dt = FRAME_MS; /* continue where it stopped after a pause */

    /* Round to whole frames, so that a timer that is a millisecond early or late does not make the motion stutter. */
    motion.behind_ms += (int32_t)dt;
    uint32_t frames = extra ? 0 : (uint32_t)(motion.behind_ms + FRAME_MS / 2) / FRAME_MS; /* the loop keeps its rhythm */
    motion.behind_ms -= (int32_t)(frames * FRAME_MS);
    motion.skip_rest += motion.skip * frames;
    motion.frame = (motion.frame + frames + (motion.skip_rest >> 8)) % LOOP_FRAMES;
    motion.skip_rest &= 255;
    motion.bob = (motion.bob + (256 + motion.skip / BOB_TYPING) * frames) % (BOB_FRAMES * 256);

    uint16_t height = (uint16_t)(256 + SWELL * motion.skip / (SKIP_MAX * 256));
    motion.skip = motion.skip * FADE_MS / (FADE_MS + dt);
    return (ww_pose_t){angle(SPEED_CLOUD), angle(SPEED_BASS), angle(SPEED_SUPERSAW), height, height};
}

/* Every fifth star is large. The large ones at the top are the star cluster NGC 1981, above the nebula. */
static const uint8_t STARS[][2] = {
    {51, 148}, {62, 69}, {27, 28}, {24, 48}, {42, 43}, {19, 31}, {29, 41}, {6, 70}, {61, 105}, {65, 23}, {15, 25}, {52, 31},
    {10, 46}, {53, 49}, {3, 39}, {20, 38}, {62, 118}, {6, 24}, {48, 38}, {2, 91}, {35, 27}, {63, 40}, {4, 143}, {52, 23},
    {64, 87}, {40, 36}, {27, 154}, {45, 140}, {58, 156}, {38, 48}, {29, 24}, {3, 104}, {47, 56}, {65, 129}, {6, 154}, {38, 145},
    {9, 33}, {63, 80}, {3, 59}, {33, 44}, {65, 54}, {58, 36}, {56, 60}, {4, 97}, {65, 98}, {42, 25}};

/* The stars that can turn into a nova, as positions in STARS: top left and bottom right. */
static const uint8_t NOVA_STARS[] = {5, 0};

static struct {
    uint32_t last_ms, key_ms;
    uint32_t keys_wpm;           /* typing speed from the key presses this half notices, in 1/256 WPM */
    int32_t glow;                /* height of the waves, 0..65536 */
    uint32_t chance_ms, nova_ms; /* last throw of the dice, start of the last nova */
    uint32_t random;
    uint8_t nova, star; /* whether a nova is running, and where */
} sky;

static void advance_sky(const ksm_state_t *s) {
    uint32_t now = s->now_ms, dt = now - sky.last_ms;
    sky.last_ms = now;
    if (dt > 500) dt = FRAME_MS;

    /* A half without the typing speed estimates it from its own key presses. It counts each as 2, because it sees
     * about half of the keys. 1 key adds 4 WPM, which fades within about 3 seconds. */
    sky.keys_wpm -= sky.keys_wpm * dt / 3000;
    if (motion.key_ms != sky.key_ms) {
        sky.key_ms = motion.key_ms;
        sky.keys_wpm += 4 * 256 * 2;
        sky.random = sky.random * 1664525 + 1013904223 + now;
    }
    int32_t wpm = s->wpm ? s->wpm : (int32_t)(sky.keys_wpm / 256);
    if (!motion.key_ms || now - motion.key_ms > TYPING_MS) wpm = 0;

    int32_t target = (wpm - GLOW_FROM_WPM) * 65536 / (GLOW_FULL_WPM - GLOW_FROM_WPM);
    if (target < 0) target = 0;
    if (target > 65536) target = 65536;
    sky.glow += (target - sky.glow) / 16 * (int32_t)dt / (GLOW_MS / 16);

    if (sky.nova && now - sky.nova_ms >= NOVA_MS) sky.nova = 0;
    if (wpm < NOVA_WPM) {
        sky.chance_ms = now;
    } else if (now - sky.chance_ms >= 1000) {
        sky.chance_ms = now;
        sky.random = sky.random * 1664525 + 1013904223;
        if (!sky.nova && (!sky.nova_ms || now - sky.nova_ms >= NOVA_MS + NOVA_PAUSE_MS) &&
            (sky.random >> 24) < NOVA_CHANCE) {
            sky.nova = 1;
            sky.nova_ms = now;
            sky.star = NOVA_STARS[sky.random >> 23 & 1];
        }
    }
}

static int nebula_at(int x, int y) {
    if (x < 0 || x >= (int)KSM_WIDTH || y < 0 || y >= (int)KSM_HEIGHT) return 0;
    return NEBULA[y][x >> 1] >> (x & 1) * 4 & 15;
}

#define INLINE static inline __attribute__((always_inline)) /* in the loops that run for every pixel */

/* The dither: which of 4 neighbouring pixels are lit, bit 0 = left, for each tone and for 4 rows that repeat. It comes from
 * a 4 x 4 Bayer matrix, with 0, 2, 4 or 8 pixels lit of 16. */
static const uint8_t DITHER[4][16] = {
    {0, 0, 0, 1, 1, 1, 1, 5, 5, 5, 5, 5, 5, 5, 5, 15},
    {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 10, 10, 10, 15},
    {0, 0, 0, 4, 4, 4, 4, 5, 5, 5, 5, 5, 5, 5, 5, 15},
    {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 10, 10, 10, 10, 15}};

static int lit(int x, int y, int tone) {
    return DITHER[y & 3][tone] >> (x & 3) & 1;
}

INLINE int clamp_tone(int tone) {
    return tone < 1 ? 1 : tone > 14 ? 14 : tone;
}

/* A sine from -64 to 64, 256 steps per turn. */
INLINE int32_t wave(uint32_t phase) {
    int32_t x = phase & 127, y = x * (128 - x) >> 6;
    return phase & 128 ? -y : y;
}

/* Where the symbol is in its movement: 0 = middle, 64 = top, 192 = bottom. */
static uint32_t bob_phase(void) {
    return motion.bob / BOB_FRAMES;
}

/* Height above the middle, in pixels. It eases in and out, so the symbol seems to hang at the top and at the bottom. */
static int bob(void) {
    int32_t u = (int32_t)((bob_phase() + 64) & 255) * 2; /* 0 = bottom, 256 = top, and back */
    if (u > 256) u = 512 - u;
    int32_t eased = (u * u * u >> 10) * (6 * u * u / 256 - 15 * u + 10 * 256) >> 14; /* 6u^5 - 15u^4 + 10u^3 */
    return (eased * 2 * BOB_PIXELS + 128) / 256 - BOB_PIXELS;
}

/* The shading is a wide wave that moves up through the nebula, lightest behind the symbol when that is at the top. */
static int32_t shade(int32_t y) {
    return wave(bob_phase() + (uint32_t)(y - KSM_HEIGHT / 2) * 2) * BOB_TONES * 4; /* in 1/256 tones */
}

/* A triangle: 256 at 0, falling to 0 at the distance `width`. */
INLINE int32_t peak(int32_t x, int32_t width) {
    if (x < 0) x = -x;
    return x < width ? 256 - x * 256 / width : 0;
}

/* The dark circle that keeps the symbol clear of the nebula: half the width of each row, without the middle. Its radius is
 * 26, that of the symbol is 24. */
#define MARGIN_ROWS 52
static const uint8_t MARGIN[MARGIN_ROWS] = {
    4, 8, 10, 12, 14, 15, 16, 17, 18, 19, 20, 21, 21, 22, 22, 23, 23, 24, 24, 24, 24, 25, 25, 25, 25, 25,
    25, 25, 25, 25, 25, 24, 24, 24, 24, 23, 23, 22, 22, 21, 21, 20, 19, 18, 17, 16, 15, 14, 12, 10, 8, 4};

/* The nova is a ring that slows down, widens and fades, followed by a dark ring and a weaker bright one. Distances are in 1/256
 * pixels: whole pixels would make the rings behind the first one jump back each time the width grows. */
typedef struct {
    int32_t x, y, r2, width, inverse, height;
    int32_t from2, to2; /* squares of the distances between which it changes the light, in whole pixels */
} nova_t;

static nova_t nova_now(uint32_t now) {
    int32_t left = (int32_t)((NOVA_MS - (now - sky.nova_ms)) * 65536 / NOVA_MS); /* 65536 at the start, 0 at the end */
    int32_t eased = 65536 - ((left / 2) * (left / 2) >> 14);                     /* fast, then slower: 0 to 65536 */
    int32_t r = 2 * 256 + NOVA_RADIUS * eased / 256, width = 4 * 256 + 5 * eased / 256, r2 = r * r >> 8;
    left >>= 8;
    return (nova_t){
        .x = STARS[sky.star][0], .y = STARS[sky.star][1], .r2 = r2, .width = width,
        .inverse = 4194304 / r, /* turns a difference of squares into a distance, in 1/32768 */
        .height = NOVA_TONES * left * (768 - left) / 512, /* fades slowly at first */
        .from2 = ((r2 - (10 * width * (r >> 4) >> 4)) >> 8) - 2, .to2 = ((r + width) * (r + width) >> 16) + 1};
}

/* The change in light at a squared distance from the nova, in 1/256 tones. */
INLINE int32_t nova_light(const nova_t *n, int32_t d2) {
    if (d2 >= n->to2 || d2 < n->from2) return 0;
    int32_t behind = (n->r2 - d2 * 256) * n->inverse >> 15; /* distance to the front, inward */
    int32_t w = n->width;
    if (behind < w) return n->height * (peak(behind, w) * 4) / 1024;
    if (behind < 3 * w) return n->height * (peak(behind - 2 * w, w) * -4) / 1024;
    return n->height * (peak(behind - 4 * w, w) * 2) / 1024;
}

/* What changes the tones of the nebula in one row. */
typedef struct {
    int32_t y, shading;      /* shading and half a tone, to round, in 1/256 tones */
    const uint16_t *lift;    /* light of the two typing waves for their sum + 32, or 0 */
    uint32_t phase1, phase2; /* of the waves at x = 0 */
    const nova_t *nova;      /* 0 if it does not reach this row */
} row_t;

/* Eight pixels from x on, with waves or a nova. */
static FAST uint32_t lit_pixels(const row_t *r, uint32_t tones, int32_t x) {
    const uint8_t *columns = DITHER[r->y & 3];
    uint32_t phase1 = r->phase1 + (uint32_t)x * 5, phase2 = r->phase2 - (uint32_t)x * 4, bits = 0;
    int32_t dx = 0, d2 = 0;
    if (r->nova) {
        dx = x - r->nova->x;
        d2 = dx * dx + (r->y - r->nova->y) * (r->y - r->nova->y);
    }
    for (uint32_t bit = 1; tones; bit <<= 1, tones >>= 4) {
        int32_t tone = tones & 15;
        if (tone == 15) {
            bits |= bit;
        } else if (tone) {
            int32_t light = 128;
            if (tone > 1) {
                light = r->shading;
                if (r->lift) {
                    int32_t w = wave(phase1) + wave(phase2);
                    if (w > -32) light += r->lift[w + 32];
                }
            }
            if (r->nova) light += nova_light(r->nova, d2);
            if (columns[clamp_tone(tone + (light >> 8))] & (bit | bit >> 4) & 15) bits |= bit;
        }
        phase1 += 5;
        phase2 -= 4;
        d2 += 2 * dx + 1;
        dx++;
    }
    return bits;
}

/* Put a whole row into the picture. Rows have 68 pixels, so every second one starts in the middle of a byte. */
INLINE void put_whole_row(uint8_t fb[KSM_FB_BYTES], int32_t y, uint32_t a, uint32_t b, uint32_t c) {
    uint8_t *out = fb + y * (int32_t)KSM_WIDTH / 8;
    if (y & 1) {
        out[0] = (uint8_t)((out[0] & 15) | a << 4);
        put32(out + 1, a >> 4 | b << 28);
        put32(out + 5, b >> 4 | c << 28);
    } else {
        put32(out, a);
        put32(out + 4, b);
        out[8] = (uint8_t)c;
    }
}

/* Paints every pixel, also the dark ones, so it comes first and needs no cleared picture. Without waves and nova, a row is a
 * copy from a stored picture. Otherwise, what the margin will cover is left dark, because working it out would be wasted. */
static FAST void draw_nebula(uint8_t fb[KSM_FB_BYTES], uint32_t now, int margin_top) {
    uint16_t lift[161];
    nova_t nova = {0};
    row_t r = {0};
    if (sky.nova) nova = nova_now(now);
    if (sky.glow > 1024) {
        for (int32_t w = 0; w <= 160; w++) lift[w] = (uint16_t)(w * GLOW_TONES * (sky.glow >> 8) / 160);
        r.lift = lift;
    }

    for (int32_t y = 0; y < (int32_t)KSM_HEIGHT; y++) {
        r.y = y;
        r.shading = shade(y) + 128;
        r.nova = sky.nova && (y - nova.y) * (y - nova.y) < nova.to2 ? &nova : 0;
        if (!r.lift && !r.nova) {
            const uint32_t *ready = NEBULA_SHADED[(r.shading >> 8) + BOB_TONES][y];
            put_whole_row(fb, y, ready[0], ready[1], ready[2]);
            continue;
        }
        /* Two slow waves that cross: one toward the lower left, one toward the lower right. */
        r.phase1 = (uint32_t)-y * 5 + now % 2800 * 256 / 2800;
        r.phase2 = (uint32_t)-y * 2 + now % 4300 * 256 / 4300;

        const uint8_t *row = NEBULA[y];
        int32_t hidden = y - margin_top; /* row of the margin */
        int32_t half = hidden >= 0 && hidden < MARGIN_ROWS ? MARGIN[hidden] : -8;
        int32_t hide_from = KSM_WIDTH / 2 - 1 - half, hide_to = KSM_WIDTH / 2 - 7 + half; /* for x of a group of 8 */
        uint32_t words[3] = {0, 0, 0};
        for (int32_t i = 0; i < 9; i++) {
            uint32_t tones = i < 8 ? get32(row + i * 4) : row[32] | (uint32_t)row[33] << 8;
            if (tones && (tones != 0x11111111 || r.nova) && (i * 8 < hide_from || i * 8 > hide_to)) {
                words[i >> 2] |= lit_pixels(&r, tones, i * 8) << (i & 3) * 8;
            }
        }
        put_whole_row(fb, y, words[0], words[1], words[2]);
    }
}

/* A single pixel would be lost in the dither, so small stars are only drawn where the sky around them is dark. */
static int dark_sky(int x, int y) {
    for (int dy = -1; dy <= 1; dy++) {
        for (int dx = -1; dx <= 1; dx++) {
            if (lit(x + dx, y + dy, nebula_at(x + dx, y + dy))) return 0;
        }
    }
    return 1;
}

/* Clear or light up to 57 pixels in one row: those that are 1 in `row`, whose bit 0 is at x. */
static void put_row(uint8_t fb[KSM_FB_BYTES], int x, int y, uint64_t row, int on) {
    uint32_t at = (uint32_t)y * KSM_WIDTH + (uint32_t)x;
    uint8_t *p = fb + (at >> 3);
    for (row <<= at & 7; row; row >>= 8, p++) {
        if (on) *p |= (uint8_t)row;
        else *p &= (uint8_t)~row;
    }
}

/* The star of a nova: it flares up, opens into a white corona around a black center, and closes again. Rows from top to bottom. */
#define FLARE_SIZE 7
static const uint8_t FLARE[3][FLARE_SIZE] = {
    {0x00, 0x08, 0x08, 0x3e, 0x08, 0x08, 0x00},  /* a cross of 5 pixels */
    {0x08, 0x1c, 0x36, 0x63, 0x36, 0x1c, 0x08},  /* the corona, 7 pixels wide */
    {0x00, 0x08, 0x1c, 0x36, 0x1c, 0x08, 0x00}}; /* smaller, with a single black pixel in the center */
static const uint16_t FLARE_CLEAR[FLARE_SIZE + 2] = {0x38, 0x7c, 0xfe, 0x1ff, 0x1ff, 0x1ff, 0xfe, 0x7c, 0x38}; /* a dark margin of 1 pixel */

static void draw_flare(uint8_t fb[KSM_FB_BYTES], int x, int y, uint32_t age) {
    const uint8_t *rows = FLARE[age < CORONA_FROM_MS ? 0 : age < CORONA_TO_MS ? 1 : 2];
    for (int i = 0; i < FLARE_SIZE + 2; i++) put_row(fb, x - 4, y - 4 + i, FLARE_CLEAR[i], 0);
    for (int i = 0; i < FLARE_SIZE; i++) put_row(fb, x - 3, y - 3 + i, rows[i], 1);
}

static void draw_stars(uint8_t fb[KSM_FB_BYTES], uint32_t now_ms) {
    static uint8_t dark[sizeof(STARS) / sizeof(STARS[0])]; /* 1 = dark sky, 2 = not, 0 = not looked up yet */
    for (uint32_t i = 0; i < sizeof(STARS) / sizeof(STARS[0]); i++) {
        int x = STARS[i][0], y = STARS[i][1];
        uint32_t beat = (now_ms / 128u + i * 23u) % 64u; /* each star twinkles every 8 seconds */
        if (i % 5u == 0) { /* a few larger ones, with a dark margin in the nebula */
            if (sky.nova && sky.star == i && now_ms - sky.nova_ms < FLARE_MS) {
                draw_flare(fb, x, y, now_ms - sky.nova_ms);
                continue;
            }
            for (int dy = -2; dy <= 2; dy++) put_row(fb, x - 2, y + dy, 31, 0);
            for (int dy = -1; dy <= 1; dy++) put_row(fb, x - 1, y + dy, dy == 0 ? 7 : 2, 1);
            if (beat < 4u) ksm_px(fb, x, y, 0);
        } else if (beat >= 4u) {
            if (!dark[i]) dark[i] = dark_sky(x, y) ? 1 : 2;
            if (dark[i] == 1) ksm_px(fb, x, y, 1);
        }
    }
}

static void draw_margin(uint8_t fb[KSM_FB_BYTES], int top) {
    for (int i = 0; i < MARGIN_ROWS; i++) {
        put_row(fb, KSM_WIDTH / 2 - 1 - MARGIN[i], top + i, ((uint64_t)1 << (2 * MARGIN[i] + 2)) - 1, 0);
    }
}

static void draw_symbol(uint8_t fb[KSM_FB_BYTES], int left, int top) {
    for (int y = 0; y < WW_SIZE; y++) put_row(fb, left, top + y, ww_mono_row(&frame, y), 1);
}

void ksm_preset_render_right(uint8_t fb[KSM_FB_BYTES], const ksm_state_t *s) {
    ww_pose_t pose = advance(s->now_ms);
    advance_sky(s);
    const int left = (KSM_WIDTH - WW_SIZE) / 2, top = 64 - bob(), margin_top = top + (WW_SIZE - MARGIN_ROWS) / 2;
    draw_nebula(fb, s->now_ms, margin_top);
    draw_bold_battery(fb, 4, 4, s->peripheral_battery, s->peripheral_charging);
    ksm_blit_mask(fb, 51, 4, 13, 11, s->peripheral_connected ? KSM_ICON_WIFI_13X11 : KSM_ICON_OFF_13X11, 1);
    draw_stars(fb, s->now_ms);
    draw_margin(fb, margin_top);

    ww_render(&frame, &pose);
    draw_symbol(fb, left, top);
    if (DARK) invert(fb);
}
