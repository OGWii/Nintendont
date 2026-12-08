#!/usr/bin/env python3
"""Replay C-to-Rust Starlet input using a linked big-endian ARM ELF.

Requires unicorn and pyelftools. Accepts the opt-in kernel.elf or a standalone
test link of the real rust_controller.c and SDK-backed Rust static library.
This deliberately does not emulate USB IOS, the PPC game, or Bluetooth.
"""
import argparse
import struct
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM, UC_MODE_BIG_ENDIAN
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_SP,
)

PAGE = 4096
RAM = 0x40000000
INPUT = RAM + PAGE - 37
PACKET = RAM + 2 * PAGE
STACK = RAM + 4 * PAGE
STOP = RAM + 5 * PAGE


def check(path):
    cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM | UC_MODE_BIG_ENDIAN)
    with path.open("rb") as stream:
        elf = ELFFile(stream)
        assert elf.elfclass == 32 and not elf.little_endian
        assert elf.header.e_machine == "EM_ARM"
        symbols = elf.get_section_by_name(".symtab")
        assert symbols is not None
        (bridge,) = symbols.get_symbol_by_name("nin_stage_gc_input")
        assert symbols.get_symbol_by_name("nin_rust_gc_validate")
        kernel_symbols = {
            sym.name: sym["st_value"] for sym in symbols.iter_symbols()
            if sym.name in {
                "HIDIRQRead", "HIDControllerReadResult", "Packet", "wMaxPacketSize",
                "bEndpointAddressController", "hidreadcontrollermsg",
                "sync_before_read", "sync_after_write", "IOS_IoctlvAsync",
            }
        }
        loaded = set()
        for segment in elf.iter_segments():
            if segment.header.p_type != "PT_LOAD" or not segment.header.p_memsz:
                continue
            start = segment.header.p_vaddr
            end = start + segment.header.p_memsz
            for page in range(start & -PAGE, (end + PAGE - 1) & -PAGE, PAGE):
                if page not in loaded:
                    cpu.mem_map(page, PAGE)
                    loaded.add(page)
            cpu.mem_write(start, segment.data())
    # Leave the page after the input unmapped to catch unintended overreads.
    cpu.mem_map(RAM, PAGE)
    cpu.mem_map(PACKET, PAGE)
    cpu.mem_map(STACK - PAGE, 3 * PAGE)

    def stage(payload, actual, capacity, *, null_input=False, null_output=False):
        sentinel = bytes([0xCC] * 64)
        cpu.mem_write(INPUT, payload)
        cpu.mem_write(PACKET, sentinel)
        cpu.reg_write(UC_ARM_REG_R0, 0 if null_input else INPUT)
        cpu.reg_write(UC_ARM_REG_R1, actual & 0xFFFFFFFF)
        cpu.reg_write(UC_ARM_REG_R2, capacity)
        cpu.reg_write(UC_ARM_REG_R3, 0 if null_output else PACKET)
        cpu.reg_write(UC_ARM_REG_SP, STACK)
        cpu.reg_write(UC_ARM_REG_LR, STOP)
        cpu.emu_start(bridge["st_value"], STOP, count=50000)
        assert cpu.reg_read(UC_ARM_REG_PC) == STOP, "bridge did not return"
        return cpu.reg_read(UC_ARM_REG_R0), bytes(cpu.mem_read(PACKET, 64))

    wired = bytes([0x14, 0x19, 0x06, 0x01, 0xFE, 0x80, 0x80, 0xFF, 0x23])
    disconnected = bytes([0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF])
    wavebird = bytes([0x22, 0x80, 0x01, 0x7F, 0x01, 0x02, 0x03, 0, 0])
    incomplete_wireless = bytes([0x20, 1, 2, 3, 4, 5, 6, 7, 8])
    fixture = b"\x21" + wired + disconnected + wavebird + incomplete_wireless
    sentinel_tail = bytes([0xCC] * 27)
    expected = b"\x21" + wired + bytes(9) + wavebird + b"\x20" + bytes(8)
    assert stage(fixture, 37, 64) == (37, expected + sentinel_tail)
    # Disconnect is a valid frame, not a dropped read, and clears held input.
    unplugged = b"\x21" + disconnected * 4
    assert stage(unplugged, 37, 64) == (37, b"\x21" + bytes(36) + sentinel_tail)

    untouched = (0, bytes([0xCC] * 64))
    assert stage(fixture[:36], 36, 64) == untouched
    assert stage(fixture, -4, 64) == untouched
    assert stage(fixture, 0, 64) == untouched
    assert stage(fixture, 38, 64) == untouched
    assert stage(fixture, 37, 36) == untouched
    assert stage(b"\x20" + fixture[1:], 37, 64) == untouched
    assert stage(fixture, 37, 64, null_input=True) == untouched
    assert stage(fixture, 37, 64, null_output=True) == untouched
    print("10/10 Starlet C/Rust handoff checks passed (ARM CPU replay; no hardware).")
    if "HIDIRQRead" not in kernel_symbols:
        return
    # Replay the real kernel dispatch as well as the standalone bridge.
    # The hooks replace IOS async submission and ARM cache maintenance only.
    hid_ctrl = 0x13005000
    hid_packet = 0x130050F0
    cpu.mem_map(hid_ctrl, PAGE)
    cpu.mem_write(hid_ctrl, struct.pack(">8I", 0x057E, 0x0337, 1, 0, 0, 0, 3, 9))

    def word(symbol, value):
        cpu.mem_write(kernel_symbols[symbol], struct.pack(">I", value & 0xFFFFFFFF))

    word("Packet", INPUT)
    word("wMaxPacketSize", 64)
    word("bEndpointAddressController", 0x81)
    word("hidreadcontrollermsg", PACKET + 256)
    calls = []

    def hook(name):
        def callback(machine, _address, _size, _user):
            calls.append((name, machine.reg_read(UC_ARM_REG_R0), machine.reg_read(UC_ARM_REG_R1)))
            machine.reg_write(UC_ARM_REG_R0, 0)
            machine.reg_write(UC_ARM_REG_PC, machine.reg_read(UC_ARM_REG_LR))
        addr = kernel_symbols[name]
        cpu.hook_add(UC_HOOK_CODE, callback, begin=addr, end=addr)

    hook("sync_before_read")
    hook("sync_after_write")
    hook("IOS_IoctlvAsync")

    def irq(payload, result):
        calls.clear()
        cpu.mem_write(INPUT, payload)
        cpu.mem_write(hid_packet, bytes([0xCC] * 64))
        word("HIDControllerReadResult", result)
        cpu.reg_write(UC_ARM_REG_SP, STACK)
        cpu.reg_write(UC_ARM_REG_LR, STOP)
        cpu.emu_start(kernel_symbols["HIDIRQRead"], STOP, count=50000)
        assert cpu.reg_read(UC_ARM_REG_PC) == STOP, "kernel did not return"
        assert [cmd for name, _, cmd in calls if name == "IOS_IoctlvAsync"] == [19]
        assert calls[-1][0] == "IOS_IoctlvAsync"
        cache_calls = [call for call in calls if call[0] != "IOS_IoctlvAsync"]
        return bytes(cpu.mem_read(hid_packet, 64)), cache_calls

    invalidate = ("sync_before_read", INPUT & -32, 64)
    flush = ("sync_after_write", hid_packet & -32, 64)
    assert irq(fixture, 37) == (expected + sentinel_tail, [invalidate, flush])
    assert irq(fixture[:36], 36) == (bytes([0xCC] * 64), [])
    assert irq(b"\x20" + fixture[1:], 37) == (bytes([0xCC] * 64), [invalidate])
    print("3/3 linked kernel HID dispatch checks passed: publish + flush, reject, requeue.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path)
    check(parser.parse_args().elf)
