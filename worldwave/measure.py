#!/usr/bin/env python3
"""Measure what each part of the display costs on the keyboard's kind of processor, an ARM Cortex-M4.

    python3 worldwave/measure.py path/to/worldwave-graphics
    (needs arm-none-eabi-gcc and: pip install unicorn capstone pyelftools)

It compiles the design as the firmware does, for size, runs it in an emulator and adds up the cycles of every instruction
that ran. The instruction counts are exact. The cycles are an estimate from ARM's timing table: they leave out waits for
flash memory. Sending the picture to the screen is not included.
"""
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM, UC_HOOK_BLOCK, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M4

HERE = Path(__file__).resolve().parent
CLOCK = 64_000_000  # Hz, nRF52840
FPS = 30
STEPS = 16          # moments per scene
SCENES = ("at rest", "typing 100 WPM", "during a nova")
CODE, STACK, STOP = 0x10000, 0x20040000, 0xF0000


def cycles(instruction):
    name, args = instruction.mnemonic, instruction.op_str
    if name.startswith(("push", "pop", "ldm", "stm")):
        return 1 + sum(2 if "-" in a else 1 for a in args.split("{")[-1].split(",")) + (2 if "pc" in args else 0)
    if name.startswith("ldrd") or name.startswith("strd"):
        return 3
    if name.startswith("ldr"):
        return 2
    if name.startswith(("sdiv", "udiv")):
        return 7  # 2 to 12, depending on the numbers
    if name.startswith(("mla", "mls")):
        return 2
    if name.startswith(("bl", "bx", "cb")) or name in ("b", "b.w", "tbb", "tbh"):
        return 3
    if name.startswith("b") and name.split(".")[0][1:] in ("eq", "ne", "hs", "lo", "mi", "pl", "vs", "vc", "hi", "ls", "ge", "lt", "gt", "le"):
        return 2  # 1 when not taken, 3 when taken
    return 1


def load(graphics):
    with tempfile.TemporaryDirectory() as tmp:
        elf = Path(tmp) / "measure.elf"
        subprocess.run(["arm-none-eabi-gcc", "-mcpu=cortex-m4", "-mthumb", "-Os", "-std=gnu11", "-ffreestanding", "-nostdlib",
                        "-I", HERE.parent / "sdk", "-I", graphics / "symbol" / "pixelart", "-I", graphics / "worldwave-pixel-font" / "c",
                        HERE / "measure.c", "-o", elf,
                        f"-Wl,-Ttext={CODE:#x},-Tdata=0x20000000,-e,frame_right", "-lgcc", "-w"], check=True)
        with elf.open("rb") as f:
            file = ELFFile(f)
            parts = [(s["p_vaddr"], s.data(), s["p_memsz"]) for s in file.iter_segments() if s["p_type"] == "PT_LOAD"]
            names = {s.name: s["st_value"] for s in file.get_section_by_name(".symtab").iter_symbols()}
    return parts, names


class Machine:
    def __init__(self, graphics):
        parts, self.names = load(graphics)
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        self.uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
        self.uc.mem_map(0, 0x100000)
        self.uc.mem_map(0x20000000, 0x40000)
        for address, data, _ in parts:
            self.uc.mem_write(address, data)
        self.decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
        self.blocks = {}
        self.uc.hook_add(UC_HOOK_BLOCK, self.block)

    def block(self, uc, address, size, _):
        key = address, size
        if key not in self.blocks:
            code = list(self.decoder.disasm(bytes(uc.mem_read(address, size)), address))
            self.blocks[key] = len(code), sum(map(cycles, code))
        count, cost = self.blocks[key]
        self.count += count
        self.cost += cost

    def call(self, name, a=0, b=0):
        self.count = self.cost = 0
        for register, value in ((UC_ARM_REG_R0, a), (UC_ARM_REG_R1, b), (UC_ARM_REG_SP, STACK), (UC_ARM_REG_LR, STOP | 1)):
            self.uc.reg_write(register, value)
        self.uc.emu_start(self.names[name] | 1, STOP)
        return self.count, self.cost


def main():
    machine = Machine(Path(sys.argv[1]))
    parts = [n for n in machine.names if n.startswith("part_")]
    table = defaultdict(dict)
    for scene in range(len(SCENES)):
        for name in ["frame_right", "frame_left", *parts]:
            total = 0
            for step in range(STEPS):
                machine.call("set_up", scene, step)
                total += machine.call(name)[1]
            table[name][scene] = total / STEPS
    print(f"{'thousand cycles per frame':28}" + "".join(f"{s:>18}" for s in SCENES))
    order = sorted(parts, key=lambda n: -table[n][0])
    for name in [*order, "frame_right", "frame_left"]:
        label = name.replace("part_", "  ").replace("frame_right", "whole right screen").replace("frame_left", "whole left screen")
        print(f"{label.replace('_', ' '):28}" + "".join(f"{table[name][s] / 1000:18.1f}" for s in range(len(SCENES))))
    print(f"{'right: ms per frame':28}" + "".join(f"{table['frame_right'][s] / CLOCK * 1000:18.2f}" for s in range(len(SCENES))))
    print(f"{'right: processor busy':28}" + "".join(f"{table['frame_right'][s] * FPS / CLOCK:18.1%}" for s in range(len(SCENES))))


if __name__ == "__main__":
    main()
