"""Generate offline browser previews, reviewed gallery frames and unsigned metadata."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import html as h

import preview
import site_metadata
from animation import animation_mode
from build import ROOT, BOARDS, KINDS, DEFAULT_PRESET, number, preset_directories, preset_dir, read, validate


def render(kind, path):
    with tempfile.TemporaryDirectory() as d:
        obj = Path(d) / "preset.o"
        subprocess.run(
            [
                "cc",
                "-std=c11",
                "-Os",
                "-ffreestanding",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-Wpedantic",
                "-I",
                str(ROOT / "sdk"),
                "-c",
                str(path),
                "-o",
                str(obj),
            ],
            check=True,
        )
        sections = subprocess.check_output(["size", str(obj)], text=True).splitlines()[1].split()
        if int(sections[1]) + int(sections[2]) > 2048:
            raise ValueError("Static data exceeds 2 KiB")
    engine = preview.LivePresetCompiler(kind, path, ROOT / "sdk")
    data = bytearray()
    try:
        motion = animation_mode(path, kind)
        wireless = kind == "sharp_mip"
        for scene in range(4 if wireless else 3):
            for i in range(1 if motion == "events" else 8):
                t = 3100 + i * 100
                state = (
                    int(scene == 1),
                    3 if scene == 1 else 0,
                    int(scene == 1),
                    0 if scene == 2 else 72,
                )
                labels = ("NAV" if scene == 1 else "BASE", "Space" if scene != 2 else "")
                if wireless:
                    _, pair, err = engine.render_mip(
                        9 if scene == 3 else 92,
                        int(scene == 1),
                        72,
                        0,
                        int(scene != 2),
                        int(scene != 1),
                        1,
                        3,
                        0 if scene == 2 else 2,
                        *state,
                        [10, 30, 44, 55, 60, 55, 44, 33, 51, 72],
                        t,
                        *labels,
                    )
                else:
                    _, pair, err = engine.render_oled(
                        *state, 8 + i, 7 + i, 0 if scene == 2 else t - 90, t, *labels
                    )
                if err:
                    raise ValueError(err)
                data.extend(pair * (8 if motion == "events" else 1))
    finally:
        engine.close()
    if not any(data):
        raise ValueError("All preview frames are empty")
    return data


def write_blob(folder, data):
    digest = hashlib.sha256(data).hexdigest()
    (folder / digest).write_bytes(data)
    return dict(sha256=digest, bytes=len(data))


def site(folder, names, firmware=None):
    folder.mkdir(exist_ok=True, parents=True)
    players = folder / "previews"
    players.mkdir(exist_ok=True)
    (players / "player.js").write_bytes((ROOT / "preview/contest-player.js").read_bytes())
    entries, ids, links = [], set(), []
    for name in names:
        meta = read(name)
        if number(name) in ids:
            raise ValueError("Preset ID collision")
        ids.add(number(name))
        wasm = {}
        meta["animation"] = {}
        for kind, spec in meta["displays"].items():
            disp = KINDS[kind]
            path = preset_dir(name) / spec["entry"]
            meta["animation"][disp] = animation_mode(path, disp)
            pixels = render(disp, path)
            module = preview.compile_wasm(disp, path, ROOT / "sdk")
            wasm[disp] = base64.b64encode(module).decode()
            if name != DEFAULT_PRESET:
                (players / f"{name}-{disp}.wasm").write_bytes(module)
            # Horizon ships in Studio already. Never list it again as a download.
            if firmware is None or name == DEFAULT_PRESET:
                continue
            frames = write_blob(folder, pixels)
            for board in spec["boards"]:
                model, _, snip = BOARDS[board]
                assets = {}
                release = None
                for role in (["left", "right", "peripheral"] if snip else ["wired"]):
                    (file,) = firmware.glob(f"{name}-{model}-{role}-*.uf2")
                    version = int(file.stem.split("-")[-1])
                    if release is not None and release != version:
                        raise ValueError("Different firmware releases")
                    release = version
                    raw = file.read_bytes()
                    marker = f"KDP1:{number(name):07x}:{model}:{role}:{version}"
                    if marker.encode() not in validate(raw, bool(snip), role):
                        raise ValueError("Wrong display firmware")
                    assets[role] = write_blob(folder, raw)
                entries.append(
                    dict(
                        id=name,
                        code=number(name),
                        name=meta["name"],
                        author=meta["author"]["name"],
                        github=meta["author"]["github"],
                        description=meta["description"],
                        board=model,
                        release=release,
                        preview=frames,
                        images=assets,
                    )
                )
        path = "" if name == DEFAULT_PRESET else name + ".html"
        links.append(dict(id=name, name=meta["name"], path=path))
        payload = dict(__KEEBART_WASM_B64__=wasm, __KEEBART_PRESET_META__=meta)
        html = site_metadata.with_metadata(
            preview.page_html(), "simulator", path, meta if path else None
        )
        html = html.replace(
            '<h1 id="preset-title">Keebart Display Preset Preview</h1>',
            f'<h1 id="preset-title">{h.escape(meta["name"])}</h1>',
        ).replace(
            '<p id="preset-subtitle">Loading preset…</p>',
            f'<p id="preset-subtitle">{h.escape(meta["tagline"])}</p>',
        )
        start = html.index('<script id="keebart-inline-config">')
        end = html.index("</script>", start)
        config = "".join(
            "window." + k + "=" + json.dumps(v).replace("<", r"\u003c") + ";"
            for k, v in payload.items()
        )
        html = html[:start] + "<script>" + config + html[end:]
        (folder / (name + ".html")).write_text(html)
    options = "".join(f'<option value="{i["id"]}">{h.escape(i["name"])}</option>' for i in links)
    for i in links:
        file = folder / (i["id"] + ".html")
        page = file.read_text().replace(
            "<!--gallery-options-->",
            options.replace(f'value="{i["id"]}"', f'value="{i["id"]}" selected'),
        )
        file.write_text(page)
    (folder / "index.html").write_bytes((folder / (names[0] + ".html")).read_bytes())
    paths = [link["path"] for link in links]
    for tool in ("designer", "guide", "contest"):
        path = tool + ".html"
        paths.append(path)
        page = site_metadata.with_metadata(preview.page_html(path), tool, path)
        (folder / path).write_text(page, encoding="utf-8")
    site_metadata.write_assets(folder, paths)
    if firmware is not None:
        (folder / "unsigned.json").write_text(json.dumps(entries, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--firmware", type=Path)
    p.add_argument("--preset")
    args = p.parse_args()
    names = [args.preset] if args.preset else list(preset_directories())
    site(args.folder, names, args.firmware)
