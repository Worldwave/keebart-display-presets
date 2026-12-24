#!/usr/bin/env python3
"""Live browser preview and standalone WebAssembly builder for Keebart OLED & Sharp MiP presets.

Usage:
  python3 preview.py
  python3 preview.py --display sharp_mip
  python3 preview.py --display oled --preset presets/official/keebart_horizon/oled/preset.c
  python3 preview.py --display sharp_mip --build-html sharp-mip-preview.html
  python3 preview.py --display oled --build-html oled-preview.html --pages-dir preview-site
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import http.server
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import webbrowser
from pathlib import Path

from animation import animation_mode

ROOT = Path(__file__).resolve().parent
DEFAULT_SDK = ROOT / "sdk"


def page_html(name: str = "index.html") -> str:
    """Inline the shared theme so downloaded previews also work as a single file."""
    folder = ROOT / "preview"
    theme = (folder / "theme.css").read_text(encoding="utf-8")
    page = (folder / name).read_text(encoding="utf-8")
    # Keep the storefront's original PNGs available in standalone previews too.
    for filename in ("apple-touch-icon.png", "favicon-32x32.png"):
        image = base64.b64encode((folder / filename).read_bytes()).decode("ascii")
        page = page.replace(f'"{filename}"', f'"data:image/png;base64,{image}"')
    for partial in ("contest-banner", "discord-link"):
        marker = f"<!--{partial}-->"
        if marker in page:
            page = page.replace(marker, (folder / f"{partial}.html").read_text(encoding="utf-8").strip())
    if name == "designer.html":
        fonts = {}
        for display, header in (("oled", "oled_canvas.h"), ("sharp_mip", "mip_canvas.h")):
            table = (DEFAULT_SDK / header).read_text().split("[95][5] = {")[1].split("};")[0]
            glyphs = [int(value, 16) for value in re.findall("0x[0-9a-fA-F]{2}", table)]
            if len(glyphs) != 475:
                raise ValueError(f"Unexpected font in {header}")
            fonts[display] = glyphs
        page = page.replace("/* SDK fonts */ {}", json.dumps(fonts))
    if name == "contest.html":
        script = (folder / "contest.js").read_text(encoding="utf-8")
        page = page.replace('<script src="contest.js"></script>', f"<script>\n{script}</script>")
    if name in ("index.html", "designer.html"):
        exports = (folder / "export.js").read_text(encoding="utf-8")
        page = page.replace('<script src="export.js"></script>', f"<script>\n{exports}</script>")
    return page.replace('<link rel="stylesheet" href="theme.css">', f"<style>\n{theme}</style>")

OLED_FB_BYTES = 64 * (128 // 8)       # 1024 bytes per half
MIP_FB_BYTES = (68 * 160) // 8        # 1360 bytes per half

OLED_NATIVE_BRIDGE_C = r"""
#include "oled_preset.h"
#include <string.h>

static void copy_ascii(char *dst, const char *src, size_t max_len) {
    size_t i = 0;
    if (src) {
        for (; src[i] != '\0' && i < max_len; i++) {
            unsigned char ch = (unsigned char)src[i];
            dst[i] = (ch >= 32u && ch <= 126u) ? (char)ch : '?';
        }
    }
    dst[i] = '\0';
}

#ifdef _WIN32
__declspec(dllexport)
#endif
void kso_bridge_render(
    uint8_t *out_left_fb,
    uint8_t *out_right_fb,
    uint8_t layer,
    uint8_t mods,
    uint8_t locks,
    uint8_t wpm,
    uint32_t left_presses,
    uint32_t right_presses,
    uint32_t last_press_ms,
    uint32_t now_ms,
    const char *layer_name,
    const char *last_key
) {
    kso_state_t state;
    memset(&state, 0, sizeof(state));
    state.layer = layer;
    state.mods = mods;
    state.locks = locks;
    state.wpm = wpm;
    state.left_presses = left_presses;
    state.right_presses = right_presses;
    state.last_press_ms = last_press_ms;
    state.now_ms = now_ms;
    copy_ascii(state.layer_name, layer_name, 32u);
    copy_ascii(state.last_key, last_key, 32u);

    kso_canvas_t canvas;
    state.is_left = true;
    memset(&canvas, 0, sizeof(canvas));
    kso_preset_render(&canvas, &state);
    memcpy(out_left_fb, canvas.fb, KSO_FB_BYTES);

    state.is_left = false;
    memset(&canvas, 0, sizeof(canvas));
    kso_preset_render(&canvas, &state);
    memcpy(out_right_fb, canvas.fb, KSO_FB_BYTES);
}
"""

MIP_NATIVE_BRIDGE_C = r"""
#include "mip_preset.h"
#include <string.h>

static void copy_ascii(char *dst, const char *src, size_t max_len) {
    size_t i = 0;
    if (src) {
        for (; src[i] != '\0' && i < max_len; i++) {
            unsigned char ch = (unsigned char)src[i];
            dst[i] = (ch >= 32u && ch <= 126u) ? (char)ch : '?';
        }
    }
    dst[i] = '\0';
}

#ifdef _WIN32
__declspec(dllexport)
#endif
void ksm_bridge_render(
    uint8_t *out_left_fb,
    uint8_t *out_right_fb,
    uint8_t central_battery,
    uint8_t central_charging,
    uint8_t peripheral_battery,
    uint8_t peripheral_charging,
    uint8_t peripheral_connected,
    uint8_t transport,
    uint8_t active_profile,
    uint8_t profiles_bonded,
    uint8_t profiles_connected,
    uint8_t layer,
    uint8_t mods,
    uint8_t locks,
    uint8_t wpm,
    const uint8_t *wpm_history,
    uint32_t now_ms,
    const char *layer_name,
    const char *last_key
) {
    ksm_state_t state;
    memset(&state, 0, sizeof(state));
    state.central_battery = central_battery;
    state.central_charging = central_charging;
    state.peripheral_battery = peripheral_battery;
    state.peripheral_charging = peripheral_charging;
    state.peripheral_connected = peripheral_connected;
    state.transport = transport;
    state.active_profile = active_profile;
    state.profiles_bonded = profiles_bonded;
    state.profiles_connected = profiles_connected;
    state.layer = layer;
    state.mods = mods;
    state.locks = locks;
    state.wpm = wpm;
    if (wpm_history) {
        memcpy(state.wpm_history, wpm_history, KSM_WPM_SAMPLES);
    }
    state.now_ms = now_ms;
    copy_ascii(state.layer_name, layer_name, 32u);
    copy_ascii(state.last_key, last_key, 23u);

    memset(out_left_fb, 0, KSM_FB_BYTES);
    ksm_preset_render_left(out_left_fb, &state);

    memset(out_right_fb, 0, KSM_FB_BYTES);
    ksm_preset_render_right(out_right_fb, &state);
}
"""

WASM_STRING_H = r"""
#pragma once
#include <stddef.h>
void *memset(void *dst, int value, size_t count);
void *memcpy(void *dst, const void *src, size_t count);
size_t strlen(const char *s);
int strcmp(const char *a, const char *b);
char *strncpy(char *dst, const char *src, size_t count);
"""

WASM_LIBC_STUBS_C = r"""
void *memset(void *dst, int value, size_t count) {
    unsigned char *p = (unsigned char *)dst;
    for (size_t i = 0; i < count; i++) {
        p[i] = (unsigned char)value;
    }
    return dst;
}

void *memcpy(void *dst, const void *src, size_t count) {
    unsigned char *d = (unsigned char *)dst;
    const unsigned char *s = (const unsigned char *)src;
    for (size_t i = 0; i < count; i++) {
        d[i] = s[i];
    }
    return dst;
}

int strcmp(const char *a, const char *b) {
    while (*a && *a == *b) { a++; b++; }
    return (unsigned char)*a - (unsigned char)*b;
}

char *strncpy(char *dst, const char *src, size_t count) {
    size_t i = 0;
    for (; i < count && src[i]; i++) dst[i] = src[i];
    for (; i < count; i++) dst[i] = 0;
    return dst;
}

size_t strlen(const char *s) {
    size_t n = 0;
    while (s[n] != '\0') n++;
    return n;
}
"""

OLED_WASM_BRIDGE_C = (
    '#include "oled_preset.h"\n#include <stddef.h>\n#include <string.h>\n'
    + WASM_LIBC_STUBS_C
    + r"""
static uint8_t g_left_fb[KSO_FB_BYTES];
static uint8_t g_right_fb[KSO_FB_BYTES];
static char g_layer_name[33];
static char g_last_key[33];

uint8_t *kso_wasm_left_fb(void) { return g_left_fb; }
uint8_t *kso_wasm_right_fb(void) { return g_right_fb; }
char *kso_wasm_layer_name(void) { return g_layer_name; }
char *kso_wasm_last_key(void) { return g_last_key; }

void kso_wasm_render(
    uint32_t layer,
    uint32_t mods,
    uint32_t locks,
    uint32_t wpm,
    uint32_t left_presses,
    uint32_t right_presses,
    uint32_t last_press_ms,
    uint32_t now_ms
) {
    kso_state_t state;
    memset(&state, 0, sizeof(state));
    state.layer = (uint8_t)layer;
    state.mods = (uint8_t)mods;
    state.locks = (uint8_t)locks;
    state.wpm = (uint8_t)wpm;
    state.left_presses = left_presses;
    state.right_presses = right_presses;
    state.last_press_ms = last_press_ms;
    state.now_ms = now_ms;
    g_layer_name[32] = '\0';
    g_last_key[32] = '\0';
    memcpy(state.layer_name, g_layer_name, sizeof(state.layer_name));
    memcpy(state.last_key, g_last_key, sizeof(state.last_key));

    kso_canvas_t canvas;
    state.is_left = true;
    memset(&canvas, 0, sizeof(canvas));
    kso_preset_render(&canvas, &state);
    memcpy(g_left_fb, canvas.fb, KSO_FB_BYTES);

    state.is_left = false;
    memset(&canvas, 0, sizeof(canvas));
    kso_preset_render(&canvas, &state);
    memcpy(g_right_fb, canvas.fb, KSO_FB_BYTES);
}
"""
)

MIP_WASM_BRIDGE_C = (
    '#include "mip_preset.h"\n#include <stddef.h>\n#include <string.h>\n'
    + WASM_LIBC_STUBS_C
    + r"""
static uint8_t g_left_fb[KSM_FB_BYTES];
static uint8_t g_right_fb[KSM_FB_BYTES];
static uint8_t g_wpm_hist[KSM_WPM_SAMPLES];
static char g_layer_name[33];
static char g_last_key[24];

uint8_t *ksm_wasm_left_fb(void) { return g_left_fb; }
uint8_t *ksm_wasm_right_fb(void) { return g_right_fb; }
uint8_t *ksm_wasm_wpm_hist(void) { return g_wpm_hist; }
char *ksm_wasm_layer_name(void) { return g_layer_name; }
char *ksm_wasm_last_key(void) { return g_last_key; }

void ksm_wasm_render(
    uint32_t central_battery,
    uint32_t central_charging,
    uint32_t peripheral_battery,
    uint32_t peripheral_charging,
    uint32_t peripheral_connected,
    uint32_t transport,
    uint32_t active_profile,
    uint32_t profiles_bonded,
    uint32_t profiles_connected,
    uint32_t layer,
    uint32_t mods,
    uint32_t locks,
    uint32_t wpm,
    uint32_t now_ms
) {
    ksm_state_t state;
    memset(&state, 0, sizeof(state));
    state.central_battery = (uint8_t)central_battery;
    state.central_charging = (uint8_t)central_charging;
    state.peripheral_battery = (uint8_t)peripheral_battery;
    state.peripheral_charging = (uint8_t)peripheral_charging;
    state.peripheral_connected = (uint8_t)peripheral_connected;
    state.transport = (uint8_t)transport;
    state.active_profile = (uint8_t)active_profile;
    state.profiles_bonded = (uint8_t)profiles_bonded;
    state.profiles_connected = (uint8_t)profiles_connected;
    state.layer = (uint8_t)layer;
    state.mods = (uint8_t)mods;
    state.locks = (uint8_t)locks;
    state.wpm = (uint8_t)wpm;
    memcpy(state.wpm_history, g_wpm_hist, KSM_WPM_SAMPLES);
    state.now_ms = now_ms;
    g_layer_name[32] = '\0';
    g_last_key[23] = '\0';
    memcpy(state.layer_name, g_layer_name, sizeof(state.layer_name));
    memcpy(state.last_key, g_last_key, sizeof(state.last_key));

    memset(g_left_fb, 0, KSM_FB_BYTES);
    ksm_preset_render_left(g_left_fb, &state);
    memset(g_right_fb, 0, KSM_FB_BYTES);
    ksm_preset_render_right(g_right_fb, &state);
}
"""
)


def find_sdk_dir(explicit: Path | None, display: str | None = None) -> Path:
    candidates = [explicit] if explicit else [
        DEFAULT_SDK,
        ROOT.parent.parent / "firmware" / "shared" / "display",
    ]
    required = (
        ["oled_preset.h", "oled_canvas.h"]
        if display == "oled"
        else ["mip_preset.h", "mip_canvas.h"]
        if display == "sharp_mip"
        else ["oled_preset.h", "mip_preset.h"]
    )
    for path in candidates:
        if path and all((path / h).is_file() for h in required):
            return path.resolve()
    raise SystemExit(f"Could not find display SDK headers ({', '.join(required)}); pass --sdk-dir.")


def find_c_compiler() -> str:
    for candidate in (os.environ.get("CC"), "cc", "clang", "gcc"):
        if candidate and shutil.which(candidate):
            return candidate
    raise SystemExit("No C compiler found (install Xcode Command Line Tools on macOS, or gcc/clang on Linux).")


def read_preset_meta(base_dir: Path, preset_label: str) -> dict:
    meta_path = base_dir / "preset.json"
    out = {
        "name": preset_label,
        "tagline": "Keebart OLED & Sharp MiP display preset",
        "author": "",
    }
    if meta_path.is_file():
        try:
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
            out["name"] = raw.get("name") or out["name"]
            out["tagline"] = raw.get("tagline") or out["tagline"]
            author = raw.get("author")
            if isinstance(author, dict):
                out["author"] = author.get("name", "")
        except Exception:
            pass
    return out


class LivePresetCompiler:
    """Compiles an OLED or Sharp MiP preset.c into a native shared library with hot reload."""

    def __init__(self, display: str, preset_c: Path, sdk_dir: Path) -> None:
        if display not in ("oled", "sharp_mip"):
            raise ValueError(f"Unsupported display: {display}")
        self.display = display
        self.preset_c = preset_c.resolve()
        self.animation = "events"
        self.sdk_dir = sdk_dir.resolve()
        self.cc = find_c_compiler()
        self.tmp = Path(tempfile.mkdtemp(prefix=f"keebart-{display}-live-"))
        self.bridge_c = self.tmp / "bridge.c"
        self.bridge_c.write_text(
            OLED_NATIVE_BRIDGE_C if display == "oled" else MIP_NATIVE_BRIDGE_C,
            encoding="utf-8",
        )
        self.lock = threading.Lock()
        self.mtime_ns = -1
        self.revision = 0
        self.error: str | None = None
        self.lib = None
        self.render_fn = None
        self.old_libs: list[Path] = []
        self._compile_locked()

    def close(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _lib_ext(self) -> str:
        sysname = platform.system()
        if sysname == "Darwin":
            return ".dylib"
        if sysname == "Windows":
            return ".dll"
        return ".so"

    def _compile_locked(self) -> None:
        try:
            self.mtime_ns = self.preset_c.stat().st_mtime_ns
            self.animation = animation_mode(self.preset_c, self.display)
        except (OSError, ValueError) as exc:
            self.error = str(exc)
            return

        self.revision += 1
        out_lib = self.tmp / f"preset_{self.revision}{self._lib_ext()}"
        cmd = [
            self.cc,
            "-std=c11",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Wpedantic",
            "-shared",
            f"-I{self.sdk_dir}",
            str(self.bridge_c),
            str(self.preset_c),
            "-o",
            str(out_lib),
        ]
        if platform.system() != "Windows":
            cmd.insert(2, "-fPIC")

        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            self.error = (proc.stderr or proc.stdout or "Compilation failed").strip()
            print(f"[{self.display} rev {self.revision}] Compile error:\n{self.error}", file=sys.stderr)
            return

        lib = ctypes.CDLL(str(out_lib))
        if self.display == "oled":
            fn = lib.kso_bridge_render
            fn.argtypes = [
                ctypes.POINTER(ctypes.c_uint8),
                ctypes.POINTER(ctypes.c_uint8),
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint32,
                ctypes.c_uint32,
                ctypes.c_uint32,
                ctypes.c_uint32,
                ctypes.c_char_p,
                ctypes.c_char_p,
            ]
        else:
            fn = lib.ksm_bridge_render
            fn.argtypes = [
                ctypes.POINTER(ctypes.c_uint8),
                ctypes.POINTER(ctypes.c_uint8),
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.POINTER(ctypes.c_uint8),
                ctypes.c_uint32,
                ctypes.c_char_p,
                ctypes.c_char_p,
            ]
        fn.restype = None
        self.lib = lib
        self.render_fn = fn
        self.error = None
        self.old_libs.append(out_lib)
        while len(self.old_libs) > 3:
            self.old_libs.pop(0).unlink(missing_ok=True)
        print(f"[{self.display} rev {self.revision}] Compiled {self.preset_c.name} cleanly")

    def maybe_reload_locked(self) -> None:
        try:
            current = self.preset_c.stat().st_mtime_ns
        except OSError:
            return
        if current != self.mtime_ns:
            self._compile_locked()

    def status(self) -> dict:
        with self.lock:
            self.maybe_reload_locked()
            return {
                "revision": self.revision,
                "error": self.error,
                "file": str(self.preset_c.relative_to(ROOT))
                if self.preset_c.is_relative_to(ROOT)
                else self.preset_c.name,
            }

    def render_oled(
        self,
        layer: int,
        mods: int,
        locks: int,
        wpm: int,
        left_presses: int,
        right_presses: int,
        last_press_ms: int,
        now_ms: int,
        layer_name: str,
        last_key: str,
    ) -> tuple[int, bytes | None, str | None]:
        with self.lock:
            self.maybe_reload_locked()
            if self.error or self.render_fn is None:
                return self.revision, None, self.error or "Preset failed to compile"
            left = (ctypes.c_uint8 * OLED_FB_BYTES)()
            right = (ctypes.c_uint8 * OLED_FB_BYTES)()
            self.render_fn(
                left,
                right,
                layer & 0xFF,
                mods & 0xFF,
                locks & 0xFF,
                wpm & 0xFF,
                left_presses & 0xFFFFFFFF,
                right_presses & 0xFFFFFFFF,
                last_press_ms & 0xFFFFFFFF,
                now_ms & 0xFFFFFFFF,
                layer_name.encode("ascii", errors="replace"),
                last_key.encode("ascii", errors="replace"),
            )
            return self.revision, bytes(left) + bytes(right), None

    def render_mip(
        self,
        central_battery: int,
        central_charging: int,
        peripheral_battery: int,
        peripheral_charging: int,
        peripheral_connected: int,
        transport: int,
        active_profile: int,
        profiles_bonded: int,
        profiles_connected: int,
        layer: int,
        mods: int,
        locks: int,
        wpm: int,
        wpm_history: list[int],
        now_ms: int,
        layer_name: str,
        last_key: str,
    ) -> tuple[int, bytes | None, str | None]:
        with self.lock:
            self.maybe_reload_locked()
            if self.error or self.render_fn is None:
                return self.revision, None, self.error or "Preset failed to compile"
            left = (ctypes.c_uint8 * MIP_FB_BYTES)()
            right = (ctypes.c_uint8 * MIP_FB_BYTES)()
            hist = (ctypes.c_uint8 * 10)(*[(v & 0xFF) for v in (wpm_history + [0] * 10)[:10]])
            self.render_fn(
                left,
                right,
                central_battery & 0xFF,
                central_charging & 1,
                peripheral_battery & 0xFF,
                peripheral_charging & 1,
                peripheral_connected & 1,
                transport & 1,
                active_profile & 0xFF,
                profiles_bonded & 0x1F,
                profiles_connected & 0x1F,
                layer & 0xFF,
                mods & 0xFF,
                locks & 0xFF,
                wpm & 0xFF,
                hist,
                now_ms & 0xFFFFFFFF,
                layer_name.encode("ascii", errors="replace"),
                last_key.encode("ascii", errors="replace"),
            )
            return self.revision, bytes(left) + bytes(right), None


def compile_wasm(display: str, preset_c: Path, sdk_dir: Path) -> bytes:
    clang = os.getenv("WASM_CC") or shutil.which("clang")
    if not clang:
        raise SystemExit("clang is required for --build-html / --pages-dir (with lld / wasm-ld).")

    with tempfile.TemporaryDirectory(prefix=f"keebart-{display}-wasm-") as td:
        tmp = Path(td)
        shim_dir = tmp / "shim"
        shim_dir.mkdir()
        (shim_dir / "string.h").write_text(WASM_STRING_H, encoding="utf-8")
        bridge = tmp / "wasm_bridge.c"
        bridge.write_text(
            OLED_WASM_BRIDGE_C if display == "oled" else MIP_WASM_BRIDGE_C,
            encoding="utf-8",
        )
        wasm_out = tmp / "preset.wasm"
        exports = (
            [
                "kso_wasm_left_fb",
                "kso_wasm_right_fb",
                "kso_wasm_layer_name",
                "kso_wasm_last_key",
                "kso_wasm_render",
            ]
            if display == "oled"
            else [
                "ksm_wasm_left_fb",
                "ksm_wasm_right_fb",
                "ksm_wasm_wpm_hist",
                "ksm_wasm_layer_name",
                "ksm_wasm_last_key",
                "ksm_wasm_render",
            ]
        )
        cmd = [
            clang,
            "--target=wasm32",
            "-ffreestanding",
            "-std=c11",
            "-O2",
            "-nostdlib",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Wpedantic",
            f"-I{shim_dir}",
            f"-I{sdk_dir}",
            "-Wl,--no-entry",
            *[f"-Wl,--export={e}" for e in exports],
            str(bridge),
            str(preset_c),
            "-o",
            str(wasm_out),
        ]
        subprocess.run(cmd, check=True)
        return wasm_out.read_bytes()


def build_wasm_preview(
    display: str,
    preset_c: Path,
    sdk_dir: Path,
    out_html: Path | None,
    pages_dir: Path | None,
) -> None:
    wasm_bytes = compile_wasm(display, preset_c, sdk_dir)
    meta = read_preset_meta(preset_c.parent.parent, preset_c.parent.name)
    meta["animation"] = {display: animation_mode(preset_c, display)}
    meta["available"] = [display]
    meta["default_display"] = display
    template = page_html()

    def inject(html: str, payload: dict) -> str:
        marker_start = '<script id="keebart-inline-config">'
        marker_end = "</script>"
        s_idx = html.index(marker_start)
        e_idx = html.index(marker_end, s_idx) + len(marker_end)
        lines = [marker_start]
        for k, v in payload.items():
            lines.append("    window." + k + " = " + json.dumps(v).replace("<", r"\u003c") + ";")
        lines.append("  </script>")
        return html[:s_idx] + "\n".join(lines) + html[e_idx:]

    if out_html:
        b64 = base64.b64encode(wasm_bytes).decode("ascii")
        standalone = inject(
            template,
            {
                "__KEEBART_PRESET_META__": meta,
                "__KEEBART_WASM_B64__": {display: b64},
            },
        )
        out_html.parent.mkdir(parents=True, exist_ok=True)
        out_html.write_text(standalone, encoding="utf-8")
        print(f"Wrote standalone {display} preview: {out_html} (wasm={len(wasm_bytes)} bytes)")

    if pages_dir:
        pages_dir.mkdir(parents=True, exist_ok=True)
        wasm_name = f"preset_{display}.wasm"
        static_html = inject(
            template,
            {
                "__KEEBART_PRESET_META__": meta,
                "__KEEBART_WASM_URLS__": {display: wasm_name},
            },
        )
        (pages_dir / "index.html").write_text(static_html, encoding="utf-8")
        (pages_dir / wasm_name).write_bytes(wasm_bytes)
        (pages_dir / "designer.html").write_text(page_html("designer.html"), encoding="utf-8")
        for name in ("guide.html", "contest.html"):
            (pages_dir / name).write_text(page_html(name), encoding="utf-8")
        print(f"Wrote static {display} preview site: {pages_dir}/ (wasm={len(wasm_bytes)} bytes)")


def discover_presets(explicit_display: str | None, explicit_preset: Path | None, name: str) -> tuple[dict[str, Path], str]:
    found: dict[str, Path] = {}
    if explicit_preset:
        disp = explicit_display or ("sharp_mip" if "mip" in str(explicit_preset).lower() else "oled")
        found[disp] = explicit_preset.resolve()
        return found, disp

    from build import KINDS, read, preset_dir
    for kind, spec in read(name)["displays"].items():
        found[KINDS[kind]] = preset_dir(name) / spec["entry"]
    if not found:
        raise SystemExit("No preset.c found (expected oled/preset.c and/or sharp_mip/preset.c).")
    default_disp = explicit_display if explicit_display in found else ("sharp_mip" if "sharp_mip" in found else "oled")
    return found, default_disp


def serve_live(
    presets: dict[str, Path],
    default_display: str,
    sdk_dir: Path,
    host: str,
    port: int,
    open_browser: bool,
) -> None:
    compilers = {disp: LivePresetCompiler(disp, path, sdk_dir) for disp, path in presets.items()}
    html_bytes = page_html().encode()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _send(self, code: int, body: bytes, content_type: str, extra: dict[str, str] | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if extra:
                for k, v in extra.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path in ("/guide.html", "/designer.html", "/contest.html"):
                self._send(200, page_html(parsed.path[1:]).encode(), "text/html; charset=utf-8")
                return
            if parsed.path in ("/", "/index.html"):
                self._send(200, html_bytes, "text/html; charset=utf-8")
                return

            if parsed.path == "/api/meta":
                info = read_preset_meta(next(iter(presets.values())).parent.parent, "Keebart Display Preset")
                info["animation"] = {d: c.animation for d, c in compilers.items()}
                info["available"] = list(compilers.keys())
                info["default_display"] = default_display
                info["displays"] = {disp: comp.status() for disp, comp in compilers.items()}
                self._send(200, json.dumps(info).encode("utf-8"), "application/json; charset=utf-8")
                return

            if parsed.path == "/api/frame":
                qs = urllib.parse.parse_qs(parsed.query)

                def get_int(key: str, default: int = 0) -> int:
                    try:
                        return int(qs.get(key, [str(default)])[0])
                    except ValueError:
                        return default

                def get_str(key: str, default: str = "") -> str:
                    return qs.get(key, [default])[0]

                disp = get_str("display", default_display)
                comp = compilers.get(disp)
                if not comp:
                    self._send(404, b"Unknown display", "text/plain; charset=utf-8")
                    return

                if disp == "oled":
                    rev, frame, err = comp.render_oled(
                        layer=get_int("layer", 0),
                        mods=get_int("mods", 0),
                        locks=get_int("locks", 0),
                        wpm=get_int("wpm", 0),
                        left_presses=get_int("lp", 0),
                        right_presses=get_int("rp", 0),
                        last_press_ms=get_int("last_ms", 0),
                        now_ms=get_int("now_ms", 0),
                        layer_name=get_str("layer_name", "BASE"),
                        last_key=get_str("last_key", ""),
                    )
                else:
                    hist_raw = get_str("wpm_hist", "0,0,0,0,0,0,0,0,0,0")
                    hist = []
                    for part in hist_raw.split(",")[:10]:
                        try:
                            hist.append(max(0, min(255, int(part))))
                        except ValueError:
                            hist.append(0)
                    rev, frame, err = comp.render_mip(
                        central_battery=get_int("c_batt", 92),
                        central_charging=get_int("c_chg", 0),
                        peripheral_battery=get_int("p_batt", 84),
                        peripheral_charging=get_int("p_chg", 0),
                        peripheral_connected=get_int("p_conn", 1),
                        transport=get_int("transport", 1),
                        active_profile=get_int("prof", 0),
                        profiles_bonded=get_int("bonded", 7),
                        profiles_connected=get_int("conn", 1),
                        layer=get_int("layer", 0),
                        mods=get_int("mods", 0),
                        locks=get_int("locks", 0),
                        wpm=get_int("wpm", 74),
                        wpm_history=hist,
                        now_ms=get_int("now_ms", 0),
                        layer_name=get_str("layer_name", "BASE"),
                        last_key=get_str("last_key", ""),
                    )

                if err or frame is None:
                    self._send(
                        500,
                        json.dumps({"revision": rev, "error": err or "Compile error"}).encode("utf-8"),
                        "application/json; charset=utf-8",
                        {"X-Preset-Revision": str(rev)},
                    )
                    return
                self._send(
                    200,
                    frame,
                    "application/octet-stream",
                    {"X-Preset-Revision": str(rev), "X-Animation": comp.animation},
                )
                return

            self._send(404, b"Not found", "text/plain; charset=utf-8")

    server = http.server.ThreadingHTTPServer((host, port), Handler)
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}/"
    print(f"Keebart Display Browser Preview running at {url}")
    for disp, path in presets.items():
        print(f"  [{disp}] Watching {path} (save to auto-recompile)")
    print("Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping preview server.")
    finally:
        server.server_close()
        for comp in compilers.values():
            comp.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--display", choices=["oled", "sharp_mip"], default=None, help="Initial or target display type")
    parser.add_argument("--preset", type=Path, default=None, help="Path to a specific preset.c file")
    parser.add_argument("--sdk-dir", type=Path, default=None, help="Directory containing display SDK headers")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address for live server")
    parser.add_argument("--port", type=int, default=8765, help="Port for live server (0 = auto)")
    parser.add_argument("--no-open", action="store_true", help="Do not automatically open a browser tab")
    parser.add_argument("--build-html", type=Path, default=None, help="Write standalone WebAssembly HTML file")
    parser.add_argument("--pages-dir", type=Path, default=None, help="Write static WebAssembly site directory")
    from build import DEFAULT_PRESET
    parser.add_argument("--name", default=DEFAULT_PRESET, help="Preset folder name")
    args = parser.parse_args()

    presets, default_display = discover_presets(args.display, args.preset, args.name)
    sdk_dir = find_sdk_dir(args.sdk_dir, args.display if (args.build_html or args.pages_dir) else None)

    if args.build_html or args.pages_dir:
        target = args.display or default_display
        build_wasm_preview(target, presets[target], sdk_dir, args.build_html, args.pages_dir)
        return

    serve_live(presets, default_display, sdk_dir, args.host, args.port, not args.no_open)


if __name__ == "__main__":
    main()
