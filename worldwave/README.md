# Source of the Keebart Worldwave preset

`presets/community/keebart_worldwave/sharp_mip/preset.c` is generated from this folder, because a preset has to be one file. Edit the files here, not that one.

| File | Purpose |
| --- | --- |
| `preset.c` | The design of both screens. Settings are at the top. |
| `bundle.py` | Writes the preset as one file. |
| `nebula.py` | Turns a photo of the Orion Nebula into the dithered background, `ww_nebula.h`, and adds the stars and short strokes of `nebula-accents.png`. |
| `nebula-accents.png`, `nebula_accents.py` | The stars and strokes, which can be edited by hand, and the script that draws their first version. |
| `measure.py`, `measure.c` | Show what each part of the display costs on an ARM Cortex-M4. |

The renderer of the symbol (`symbol/pixelart`) and the font (`worldwave-pixel-font`) are not here. They live in the private repository [worldwave-graphics](https://github.com/Worldwave/worldwave-graphics), because videos and web pages use them too. You need a copy of it to build:

```sh
python3 worldwave/bundle.py path/to/worldwave-graphics
python3 preview.py --display sharp_mip --preset presets/community/keebart_worldwave/sharp_mip/preset.c
```

After a change, check the cost, which decides the battery life:

```sh
python3 worldwave/measure.py path/to/worldwave-graphics
```

It counts the processor cycles of each part per frame, in an emulator. On 2026-12-22, before and after the savings, in thousands per frame:

| Right screen | Before | After |
| --- | --- | --- |
| At rest | 877 | 244 |
| Typing at 100 WPM | 1,456 | 613 |
| During a nova | 1,850 | 895 |

At 30 frames per second, a 64 MHz processor has about 2,133 per frame.
