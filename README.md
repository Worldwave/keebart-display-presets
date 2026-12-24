# Keebart display presets

Design the left and right displays of a Keebart split keyboard. Use the visual designer or write a renderer in C. The simulator shows both halves as you type. You can try it without a keyboard or a Studio checkout.

[Open the simulator](https://displays.keebart.com/) · [Design a display](https://displays.keebart.com/designer.html) · [Creator guide](https://displays.keebart.com/guide.html)

## Creator guide

Try both versions of **Keebart Horizon** in the [simulator](https://displays.keebart.com/). OLED shows a moonlit mountain scene. Sharp MiP shows a lighthouse and wireless status.

- [Official designs](presets/official) contain the renderers maintained by Keebart.
- [Community designs](presets/community) are contributed one folder at a time. [Fork this repository](https://github.com/Keebart/display-presets/fork), clone your fork and [submit a pull request](#submit-a-pull-request).

### Clone your fork

Replace `YOUR_USERNAME` with your GitHub username. The commands below use the example name `my_design`. Pick a unique name and use it throughout.

```sh
git clone https://github.com/YOUR_USERNAME/display-presets.git
cd display-presets
git switch -c add-my-design
```

### Create your design

You need Python 3.10 or later and a C compiler such as Clang or GCC. Run the commands from the folder containing `preview.py`.

1. Copy [`presets/official/keebart_horizon`](presets/official/keebart_horizon) to `presets/community/my_design`. Leave the official files unchanged. On macOS or Linux, run `cp -R presets/official/keebart_horizon presets/community/my_design`.
2. Edit the new folder’s `preset.json`. Set `id` to the folder name. Start with a lowercase letter and use up to 32 lowercase letters, digits or underscores. Update the name, tagline, description, author and GitHub link.
3. Start the local simulator.

```sh
python3 preview.py --name my_design
```

The simulator opens in your browser and recompiles your design when you save. Only run it on code you trust. It loads a native library.

### Design both halves

Open the [display designer](https://displays.keebart.com/designer.html), select your screen type and drag items into place. Select an item and use the arrow keys to move it one pixel at a time. Use **Left screen** or **Right screen** to move an item between halves.

Choose **Animation** for the selected screen type. Add **Sweep** to try a moving indicator. The setting travels with the design. Static labels stay still in every mode.

| Mode | When it redraws | First line of `preset.c` |
| --- | --- | --- |
| Battery saver | Only on key or status changes | `// Animation: events` |
| Balanced | 10 frames per second, then 2 after 10 seconds without input. Pauses after a minute and resumes on input. | `// Animation: balanced` |
| Always animated | 10 frames per second while the display is awake | `// Animation: always` |

Both OLED and Sharp MiP support all three modes. Timed rates are targets. Status changes can still update the screen immediately. Each half uses the key activity it receives. When coding by hand, include one of the lines above and use `s->now_ms` in your drawing function. Designs without a directive retain the original timing of their display type.

Choose **Export preset.c** and replace the matching file in your community folder.

| Your display | Where to save the exported file |
| --- | --- |
| OLED | `presets/community/my_design/oled/preset.c` |
| Sharp MiP | `presets/community/my_design/sharp_mip/preset.c` |

Export each screen type separately. If your design supports just one type, remove the other entry from `displays` in `preset.json` and delete its folder. Return to the simulator to check the exact pixels.

### Test on your keyboard

You can try a design on your own keyboard before submitting it. This installs firmware and stays on the keyboard until you replace it. Each design change needs another build and installation. For instant feedback while editing, use the simulator.

Start with a working keyboard running the firmware for your installed version of Keebart Studio (0.15.4 or newer). Back up your settings in Studio. Only build code you trust, because it runs as keyboard firmware. A public fork is visible to everyone. For unpublished source, use the local build below.

1. Push your design folder to a branch in your fork. If you forked earlier, sync the default branch first so it includes the new workflow.
2. In **your fork**, open **Actions** and enable workflows if prompted. Choose **Test on my keyboard → Run workflow** and select the branch containing your design.
3. Enter the folder ID, for example `my_design`. Select the exact keyboard model, including the BT suffix where applicable. Choose **standard** for six columns or **compact** for five. Sofle uses standard.
4. Choose the physically installed screens, even if you have swapped the left and right artwork. Choose **direct** for wired keyboards and normal BT use. Choose **dongle** only for a BT keyboard already set up with a Keebart receiver. Enter the matching Studio version without the leading `v`.
5. Run the workflow. Open the completed run and download the ZIP under **Artifacts**. Extract it and check **READ-ME.txt** against your hardware. Stop if anything differs. Use only the files from this run.

Close Studio and other keyboard tools. Install both halves, including a half without a screen. Wait for each drive to disappear and the half to restart before unplugging USB.

- **Wired OLED** — Unplug USB before separating or joining the halves. Connect one half at a time by USB. Hold BOOT, tap RESET and release BOOT. Copy the same `both-halves` file to each half’s `RPI-RP2` drive.
- **Bluetooth Sharp MiP** — Turn off both halves and unplug any receiver. Connect one half by USB and press RESET twice quickly. Copy only its matching `left` or `right` file to the keyboard drive. Repeat for the other half. In dongle mode, `left-dongle` goes on the left keyboard half. Leave the receiver firmware alone. Restart both halves together.

Reconnect and try your design. To return to the official design, choose **Displays → Keebart Horizon → Install design** in Studio. **On Studio 0.15.4, return to Horizon before updating Studio** so the updater can find a matching design. Keep your source if you want to rebuild for a later version.

#### Local keyboard test

With the [firmware build tools](#browser-preview-and-builds) and a fresh checkout of the matching public firmware tag, run one of these examples. Use a new output directory each time.

```sh
python3 keyboard_build.py my_design corne_choc_pro compact both /path/to/qmk out-wired
python3 keyboard_build.py my_design sofle_choc_pro_bt standard right /path/to/zmk-config out-bt
```

Append `--connection dongle` for an existing BT dongle setup. The lower-level `build.py` and pull request artifacts are for integration checks. They omit the hardware selection required for manual installation.

### Submit a pull request

**[Winter Display Contest](https://displays.keebart.com/contest.html#boards)** — Sign in with GitHub and choose **Join contest** before opening a contest pull request. Your username must appear on the public participant list through voting. Use the same account to submit during the entry period. A pull request opened before registration cannot qualify. Regular contributions and voting don’t require public registration.

Include “Winter contest” and Sharp MiP, OLED or both in the title. Include an open-source license in the preset folder and attach an image or animation for each display type to the pull request. One preset can compete on both boards in a single pull request.

Check typing, layer changes, held modifiers, long labels and idle screens. For wireless displays, also check low battery and connection loss.

Choose **Export preview** in the designer or simulator. For custom code, use the local simulator running your design. Pick **PNG** for the current view, or **WebP** or **GIF** for a 2.4-second loop. Both halves appear together. Turn off **Simulate typing** to show just the animation. Preview the result, then download it.

Commit only your design folder. Leave compiled firmware, generated previews and local settings out of the commit.

```sh
git add presets/community/my_design
git diff --cached --stat
git commit -m "Add my display design"
git push -u origin add-my-design
```

1. [Open the comparison page](https://github.com/Keebart/display-presets/compare) and choose **compare across forks**.
2. Set the base to `Keebart/display-presets` on `main`. Select your fork and `add-my-design` as the head branch.
3. Choose **Create pull request**. Drag the PNG or animation into the pull request description, list supported keyboards and explain any third-party credits and redistribution permissions.

A maintainer may need to approve the workflow for first-time contributors. GitHub Actions checks the preview and builds the supported firmware variants. Follow the checks on your pull request. Push fixes to the same branch to update the submission.

Studio generates its gallery previews from the renderer. Attached images are for review only.

**What happens after review?** Merged designs appear in the [public simulator](https://displays.keebart.com/) after the site rebuilds. For an eligible Winter contest entry, the same deployment adds the design to its [contest board or boards](https://displays.keebart.com/contest.html#boards). Keep the contest title and stay registered through voting. We list one design per creator on each board. A fix to an existing design keeps the original creator.

Studio distribution requires a separate Keebart review of the exact source revision. Once approved, the design is built for compatible keyboards and listed in Studio’s Community tab through a signed catalog. Each new Studio release rebuilds approved designs. Keep the folder ID stable for future updates.

## Drawing directly in C

The SDK and examples are self-contained. No Studio checkout, configuration service, hardware or signing credentials are required.

| Display | Files | Rendering |
| --- | --- | --- |
| OLED · Corne Choc Pro and Sofle Choc Pro | `oled/preset.c`, `sdk/oled_canvas.h` | 64 × 128. Implement `kso_preset_render`. Use `state->is_left` to select the side. Animation uses `now_ms`. |
| Sharp MiP · Corne Choc Pro BT, Sofle Choc Pro BT and Piantor Pro BT | `sharp_mip/preset.c`, `sdk/mip_canvas.h` | 68 × 160. Implement `ksm_preset_render_left` and `ksm_preset_render_right`. Animation uses `now_ms`. A disconnected peripheral can have limited telemetry. |

Read the two `*_preset.h` headers for the state fields and flags. Use the SDK helpers to clip pixels and write text. Keep drawing bounded, integer-only, with at most 2 KiB of static writable data. No heap, sleeps, polling loops, device access, persistent storage, communication or input handling. Do not record key history. The firmware owns power, startup, rotation, sleep and the wireless link.

## Browser preview and builds

Run `python3 gallery.py site` with Clang and wasm-ld to build a standalone simulator for every design. Open `site/index.html`. Set `WASM_CC` to the Clang path if required. The visual designer and regular simulator also work through the local preview server.

GitHub Actions builds the supported variants in independent checkouts for pull requests and manual builds. Only merged designs appear in the public simulator. The simulator build contains no installable firmware. The site separately mirrors verified, signed Studio releases. The workflow accepts exact public firmware commit IDs for reproducible rebuilds. Wired boards use one application for both halves. Wireless boards use the direct left, right and dongle-mode left peripheral. Halves without screens use standard firmware. Use the browser-preview artifact to inspect your design before trying it on a keyboard.

For a local firmware build use a disposable firmware checkout with the appropriate toolchain. These commands build a wired Corne and a wireless Corne left half.

```sh
python3 build.py my_design corne_choc_pro wired /path/to/qmk out
python3 build.py my_design corne_choc_pro_bt left /path/to/zmk-config out
```

For ZMK, run inside a West workspace with `ZMK_APP` pointing to the ZMK app. Do not use your development checkout for scratch builds. The builder sets a display identity in the boot report, compiles the chosen renderer and checks the application bounds. It never writes to a keyboard.

## Review and inclusion

Passing the build makes a design eligible for human review. Reviewers check code, attribution, screen readability and power use. Accepted source is rebuilt with the supported firmware before distribution. The public workflow cannot sign a gallery. Studio accepts approved, signed entries for the specific model, role and firmware release. Firmware changes require a rebuild. Keep your folder ID stable so users can retain their selection.
