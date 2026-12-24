"""Prepare a manually installed keyboard test. No signing, publishing or USB access."""
import argparse
import os
import re
import struct
import tempfile
import zlib
from pathlib import Path

from build import BOARDS, KEYBOARD_TEST_BIT, build, number, read, validate

# Fixed layout identifiers used in the firmware's KSHW0001 application record.
MODELS = {
    "corne_choc_pro": 0x0004,
    "sofle_choc_pro": 0x0005,
    "corne_choc_pro_bt": 0x0304,
    "sofle_choc_pro_bt": 0x0305,
    "piantor_pro_bt": 0x0306,
}
SCREENS = {"left": 2, "right": 4, "both": 6}


def plan(board, size, displays, connection):
    if board not in MODELS or size not in ("standard", "compact") or displays not in SCREENS:
        raise ValueError("Check the keyboard, size and installed screens")
    if size == "compact" and board.startswith("sofle_"):
        raise ValueError("Sofle requires standard size")
    wireless = bool(BOARDS[board][2])
    if connection not in ("direct", "dongle") or (connection == "dongle" and not wireless):
        raise ValueError("Dongle mode is only for a BT keyboard already set up with a receiver")
    flags = SCREENS[displays] | int(size == "compact")
    left = "peripheral" if connection == "dongle" else "left"
    roles = (left, "right") if wireless else ("wired",)
    return flags, roles


def stamp(data, board, role, flags, preset):
    """Match Studio's record and CRC. Never change addresses or append flash blocks."""
    model = MODELS[board]
    wireless = bool(BOARDS[board][2])
    if role not in (("left", "right", "peripheral") if wireless else ("wired",)):
        raise ValueError("Wrong firmware role")
    if flags not in range(2, 8) or (flags & 1 and board.startswith("sofle_")):
        raise ValueError("Invalid keyboard layout")
    payload = validate(data, wireless, role)
    marker = f"KDP1:{number(preset) | KEYBOARD_TEST_BIT:07x}:{BOARDS[board][0]}:{role}:".encode()
    if payload.count(marker) != 1:
        raise ValueError("Wrong test design, keyboard or half")
    header = b"KSHW0001" + struct.pack("<HB", model, 1)
    if payload.count(header) != 1:
        raise ValueError("Missing or ambiguous hardware record")
    offset = payload.index(header)
    if payload[offset + 11:offset + 16] != bytes(5):
        raise ValueError("Expected an unconfigured hardware record")
    record = header + bytes([flags])
    record += struct.pack("<I", zlib.crc32(record))
    result = bytearray(data)
    # A record may span two 256-byte UF2 payloads, but never a gap in flash.
    first = struct.unpack_from("<I", data, 512 * (offset // 256) + 12)[0] + offset % 256
    for i, value in enumerate(record):
        block, pos = divmod(offset + i, 256)
        if struct.unpack_from("<I", data, 512 * block + 12)[0] + pos != first + i:
            raise ValueError("Discontinuous hardware record")
        result[512 * block + 32 + pos] = value
    checked = validate(result, wireless, role)
    if checked[offset:offset + 16] != record:
        raise ValueError("Hardware verification failed")
    return bytes(result)


def check_selection(preset, board, size, displays, connection):
    version = os.getenv("STUDIO_VERSION")
    if version is not None and (
        not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)
        or tuple(map(int, version.split("."))) < (0, 15, 4)
    ):
        raise ValueError("Use a published Studio version from 0.15.4 onwards, without the v")
    flags, roles = plan(board, size, displays, connection)
    kind = "sharp_mip_68x160" if BOARDS[board][2] else "oled_64x128"
    if board not in read(preset)["displays"].get(kind, {}).get("boards", []):
        raise ValueError("This design does not list the selected keyboard in preset.json")
    return flags, roles


def prepare(preset, board, size, displays, connection, source, out):
    flags, roles = check_selection(preset, board, size, displays, connection)
    if out.exists():
        raise ValueError("Choose a new output directory to avoid mixing builds")
    version = os.getenv("STUDIO_VERSION", "")
    images = {}
    release = None
    with tempfile.TemporaryDirectory() as work:
        for role in roles:
            screen = role == "wired" or bool(flags & (4 if role == "right" else 2))
            raw = build(preset, board, role, source, Path(work), keyboard_test=True, screen=screen)
            side = {"wired": "both-halves", "left": "left", "peripheral": "left-dongle",
                    "right": "right"}[role]
            current = raw.stem.rsplit("-", 1)[-1]
            if release is not None and current != release:
                raise ValueError("Different firmware releases for the two halves")
            release = current
            name = f"{side}-{board}-{size}-{displays}-display-{preset}-{release}.uf2"
            images[name] = stamp(raw.read_bytes(), board, role, flags, preset)
    out.mkdir(parents=True)
    for name, image in images.items():
        (out / name).write_bytes(image)
    if roles == ("wired",):
        steps = ("Unplug USB before separating or joining the halves. Connect one half at a time. "
                 "Hold BOOT, tap RESET and release BOOT. Copy the same file to each half's RPI-RP2 drive.")
    else:
        steps = ("Turn off both halves. Connect just one half by USB and press RESET twice quickly. "
                 "Copy only the matching left or right file to its keyboard drive. Repeat for the other half. "
                 "Never copy a half image to a receiver. Restart both halves together.")
    version_label = f" (Studio {version})" if version else ""
    notes = f"""Keyboard test for {preset}
Keyboard: {board} / {size} / {connection}
Installed screens: {displays}
Firmware: {release}{version_label}

Use only on a working Studio keyboard with the exact selected layout and matching firmware version.
Back up your settings in Studio before starting. Close Studio and other keyboard tools.
{steps}
Wait for each copy and restart to finish before unplugging USB.
To return to the official design, install Keebart Horizon in Studio under Displays.
On Studio 0.15.4, do this before updating Studio to avoid a missing design during the next update.
Keep your design source. A regular Studio update cannot rebuild your test design.
"""
    (out / "READ-ME.txt").write_text(notes, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preset")
    parser.add_argument("board", choices=MODELS)
    parser.add_argument("size", choices=["standard", "compact"])
    parser.add_argument("displays", choices=SCREENS)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--connection", choices=["direct", "dongle"], default="direct")
    args = parser.parse_args()
    prepare(args.preset, args.board, args.size, args.displays, args.connection,
            args.checkout.resolve(), args.output.resolve())
