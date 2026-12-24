#!/usr/bin/env python3
"""Build a display in a disposable public firmware checkout. Never signs or flashes."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess

from animation import animation_mode, animation_sources

ROOT = Path(__file__).resolve().parent
BOARDS = {
    "corne_choc_pro": ("CorneChocPro", "corne_choc_pro/standard", ""),
    "sofle_choc_pro": ("SofleChocPro", "sofle_choc_pro", ""),
    "corne_choc_pro_bt": ("CorneChocProBt", "corne_choc_pro", "keebart-studio"),
    "sofle_choc_pro_bt": ("SofleChocProBt", "sofle_choc_pro", "keebart-studio-sofle-bt"),
    "piantor_pro_bt": ("PiantorProBt", "piantor_pro_bt", "keebart-studio-piantor-bt"),
}
KINDS = {"oled_64x128": "oled", "sharp_mip_68x160": "sharp_mip"}


DEFAULT_PRESET = "keebart_horizon"
KEYBOARD_TEST_BIT = 0x10000000


def number(name):
    if name == DEFAULT_PRESET:
        return 0  # Horizon is already installed in standard Studio firmware.
    return int(hashlib.sha256(name.encode()).hexdigest()[:7], 16) or 1


def preset_directories():
    """Order the built-in default first and reject ambiguous or linked IDs."""
    folders = {}
    for group in ("official", "community"):
        root = ROOT / "presets" / group
        if root.resolve() != root:
            raise ValueError("Links are not allowed")
        for path in sorted(root.iterdir()):
            if path.is_symlink():
                raise ValueError("Links are not allowed")
            if not path.is_dir():
                continue
            name = path.name
            if not re.fullmatch("[a-z][a-z0-9_]{0,31}", name):
                raise ValueError("Use a lowercase preset folder name")
            if name in folders or name in {"index", "designer", "guide", "contest"}:
                raise ValueError(f"Duplicate or reserved design ID: {name}")
            folders[name] = path
    if folders.get(DEFAULT_PRESET) != ROOT / "presets" / "official" / DEFAULT_PRESET:
        raise ValueError("Missing official Keebart Horizon preset")
    return {DEFAULT_PRESET: folders.pop(DEFAULT_PRESET), **folders}


def preset_dir(name):
    try:
        return preset_directories()[name]
    except KeyError:
        raise ValueError(f"Unknown preset: {name}") from None


def read(name):
    path = preset_dir(name)
    if path.resolve() != path or any(p.is_symlink() for p in path.rglob("*")):
        raise ValueError("Links are not allowed")
    meta = json.loads((path / "preset.json").read_text())
    if meta["schema"] != 2 or meta["id"] != name or not meta["displays"]:
        raise ValueError("Expected schema 2 and a matching preset id")
    for text, maximum in [
        (meta["name"], 48),
        (meta["description"], 280),
        (meta["tagline"], 90),
        (meta["author"]["name"], 48),
    ]:
        if not text.strip() or not text.isprintable() or len(text) > maximum:
            raise ValueError("Check preset name, description, tagline and author")
    if len(meta["description"].encode()) > 1024 or len(meta["author"]["github"].encode()) >= 256:
        raise ValueError("Description or GitHub link is too long")
    if not re.fullmatch(r"https://github.com/[\w-]+(?:/[\w.-]+)?", meta["author"]["github"]):
        raise ValueError("Use a GitHub profile or repository URL")
    for kind, spec in meta["displays"].items():
        entry = KINDS[kind] + "/preset.c"
        if spec["entry"] != entry or not (path / entry).is_file() or not spec["boards"]:
            raise ValueError("Expected " + entry + " and at least one board")
        animation_mode(path / entry)
        if not isinstance(spec["boards"], list) or len(set(spec["boards"])) != len(spec["boards"]):
            raise ValueError("List each supported board once")
        for board in spec["boards"]:
            if bool(BOARDS[board][2]) != (kind == "sharp_mip_68x160"):
                raise ValueError("Unsupported display on " + board)
    return meta


def validate(data, wireless, role):
    family, start, end = (
        (0xADA52840, 0x26000, 0xE4000 if role == "left" else 0xEC000)
        if wireless
        else (0xE48BFF56, 0x10000000, 0x101F4000)
    )
    if not data or len(data) % 512:
        raise ValueError("Incomplete firmware")
    payload = bytearray()
    last = start
    for i in range(len(data) // 512):
        off = 512 * i
        m, n, flags, addr, size, seq, total, chip = struct.unpack_from("<8I", data, off)
        if (
            m != 0xA324655
            or n != 0x9E5D5157
            or chip != family
            or flags != 0x2000
            or size != 256
            or seq != i
            or total != len(data) // 512
            or addr < last
            or addr + size > end
            or addr % 256
            or (not i and addr != start)
            or struct.unpack_from("<I", data, off + 508)[0] != 0xAB16F30
        ):
            raise ValueError(f"Invalid firmware block {i} at {addr:#x}")
        last = addr + size
        payload.extend(data[off + 32 : off + 288])
    if b"KSV1" not in payload:
        raise ValueError("Missing Studio marker")
    return payload


def build(name, board, role, source, out, *, keyboard_test=False, screen=True):
    meta = read(name)
    model, base, snippet = BOARDS[board]
    kind = "sharp_mip_68x160" if snippet else "oled_64x128"
    if board not in meta["displays"].get(kind, {}).get("boards", []):
        raise ValueError("Board not supported by this preset")
    if role not in (["left", "right", "peripheral"] if snippet else ["wired"]):
        raise ValueError("Wrong firmware role")
    path = preset_dir(name) / meta["displays"][kind]["entry"]
    common = source / ("studio" if snippet else "keyboards/keebart/common")
    release = int(
        re.search(r"#define KEEBART_RELEASE_ID (\d+)", (common / "release.h").read_text())[1]
    )
    # Reserve the upper bits in the existing boot report. The low bit remains
    # the retained-history flag. No persistent data or additional radio traffic.
    diag = common / "diagnostics/diagnostics.h"
    original = diag.read_text()
    old = "kdg_add(r,0,KDG_BOOT,reset,r->retained);"
    if original.count(old) != 1:
        raise ValueError("Unknown diagnostic schema")
    # Gallery IDs use exactly 28 bits. Keep test firmware distinct even for
    # a fork of a listed design. The low bit in the boot record is retained.
    code = number(name) | (KEYBOARD_TEST_BIT if keyboard_test else 0)
    marker = f"KDP1:{code:07x}:{model}:{role}:{release}"
    insert = (
        'static const volatile char identity[]="' + marker + '";'
        " (void)identity[0]; kdg_add(r,0,KDG_BOOT,reset,r->retained | "
        + str(code << 1)
        + "u);"
    )
    if not screen and not (keyboard_test and snippet):
        raise ValueError("Only a wireless keyboard test can omit a screen")
    changes = (
        animation_sources(source, common, bool(snippet), animation_mode(path)) if screen else {}
    )
    changes[diag] = original.replace(old, insert)
    originals = {file: file.read_bytes() for file in changes}
    try:
        for file, text in changes.items():
            file.write_text(text)
        if snippet:
            app = Path(os.environ.get("ZMK_APP", "zmk/app")).resolve()
            side = "right" if role == "right" else "left"
            builddir = out / ("build-" + model + "-" + role)
            options = [
                "-DZMK_CONFIG=" + str(source / "config"),
                "-DZMK_EXTRA_MODULES=" + str(source),
            ]
            if screen:
                options += ["-DSHIELD=sharp_mip", "-DKEEBART_MIP_PRESET_FILE=" + str(path)]
            snip = snippet if role == "left" else "keebart-studio-peripheral"
            if os.environ.get("ZEPHYR_MODULES"):
                subprocess.run(
                    [
                        "cmake",
                        "-GNinja",
                        "-S",
                        str(app),
                        "-B",
                        str(builddir),
                        "-DBOARD=" + base + "_" + side,
                        "-DSNIPPET=" + snip,
                        "-DZEPHYR_BASE=" + os.environ["ZEPHYR_BASE"],
                        "-DZEPHYR_MODULES=" + os.environ["ZEPHYR_MODULES"],
                        *options,
                    ],
                    check=True,
                )
                subprocess.run(["cmake", "--build", str(builddir)], check=True)
            else:
                subprocess.run(
                    [
                        "west",
                        "build",
                        "-s",
                        str(app),
                        "-d",
                        str(builddir),
                        "-b",
                        base + "_" + side,
                        "-S",
                        snip,
                        "--",
                        *options,
                    ],
                    check=True,
                )
            data = (builddir / "zephyr/zmk.uf2").read_bytes()
        else:
            dest = common / "display/presets" / "creator_build"
            dest.mkdir(exist_ok=True)
            shutil.copyfile(path, dest / "preset.c")
            flag = r"-DKEEBART_OLED_PRESET_FILE=\"display/presets/creator_build/preset.c\""
            subprocess.run(
                [
                    "make",
                    "-C",
                    str(source),
                    "-j4",
                    "keebart/" + base + ":studio",
                    "EXTRAFLAGS=" + flag,
                ],
                check=True,
            )
            data = (source / ("keebart_" + base.replace("/", "_") + "_studio.uf2")).read_bytes()
    finally:
        for file, data_before in originals.items():
            file.write_bytes(data_before)
    if marker.encode() not in validate(data, bool(snippet), role):
        raise ValueError("Missing preset identity")
    out.mkdir(exist_ok=True, parents=True)
    image = out / f"{name}-{model}-{role}-{release}.uf2"
    image.write_bytes(data)
    return image


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("preset")
    p.add_argument("board", choices=BOARDS)
    p.add_argument("role", choices=["wired", "left", "right", "peripheral"])
    p.add_argument("checkout", type=Path, help="Dedicated disposable firmware checkout")
    p.add_argument("output", type=Path)
    args = p.parse_args()
    build(args.preset, args.board, args.role, args.checkout.resolve(), args.output.resolve())
