# Starlet controller protocol pilot

This opt-in integration uses the shared `ogc-controller-protocol` Rust
crate from a sibling `libogc-rs` checkout. It proves one path in
Nintendont's ARM kernel, not new Bluetooth support. The Nintendo Wii U
GameCube USB adapter (057e:0337, standard four-port mapping) exercises an
existing IOS USB path and the existing PowerPC pad packet format. It is a
test path, not a hardware adapter requirement for a future Joy-Con driver.

- The HID thread captures the completed IOS result before acknowledging it.
- The kernel invalidates the completed input's 32-byte cache lines before
  reading it. The Rust decoder checks the exact 37-byte report and header.
- The C bridge preserves connected port bytes, including rumble status,
  and clears disconnected port controls. A malformed transfer does not
  replace the last valid packet.
- The kernel flushes the aligned lines covering the written shared packet
  and then submits the next asynchronous read. No heap allocation, wait,
  or additional IOS round trip is introduced in that path.
- The game-side PPC decoder and all other controller routes remain
  unchanged. No new shared-memory layout or live Bluetooth handoff is
  introduced.

## Build and run the CPU checks

Use the normal Nintendont toolchain and prepare the same intermediate
archives/headers as a standard kernel build. Put WeeToolz `libogc-rs` next
to the Nintendont checkout at SDK commit
`5c9b8ede96d5317fc39f01fd08f8367d5bbf0ef6`, or an API-compatible successor.
Use the SDK nightly, with `rust-src` installed, for the added Rust target.

```sh
make -C kernel NIN_RUST_CONTROLLERS=1
python3 scripts/test_rust_controller_bridge.py kernel/kernel.elf
```

The test needs Unicorn and pyelftools. It executes the actual linked
big-endian ARM C/Rust bridge and HID interrupt dispatch, with hooks only
for IOS submission and cache syscalls. It checks exact packet bytes,
unaligned input, field/port order, disconnected port clearing, failure
without publication, aligned invalidate/flush ranges, and read requeue
ordering. The tests do **not** emulate physical cache coherency, IOS USB
transport, the PPC game, or input latency.

The option is off by default. Use separate build directories/checkouts,
or clean the kernel build before switching modes so the fixed kernel
output is not reused. No kernel, ISO, emulator profile, or build artifacts
belong in this source patch.

## Bluetooth still pending

The existing ARM Bluetooth host starts from registered Wii controller
records and does not implement Joy-Con discovery/authentication. A native
Joy-Con path needs Starlet-side connection handling and setup, then
publication into the appropriate in-game pad slot. The SDK's existing
packet and setup code can be reused there without a second implementation.
Physical Wii verification must cover cache behavior, held input on
disconnect, and timing under game load.
