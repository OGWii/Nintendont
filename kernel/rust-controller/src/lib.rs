#![no_std]

use ogc_controller_protocol::gamecube_usb::decode_usb_gamecube_adapter_report;

const GC_REPORT_BYTES: usize = 37;

/// Validate the adapter packet using the SDK decoder and return a connected
/// port mask, or -1 for a packet with an invalid header or transfer length.
///
/// # Safety
/// If `bytes` is non-null and `length` is 37, the caller must provide 37
/// initialized bytes that are readable and not concurrently modified.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn nin_rust_gc_validate(bytes: *const u8, length: u32) -> i32 {
    if bytes.is_null() || length as usize != GC_REPORT_BYTES {
        return -1;
    }
    // SAFETY: checked the report length and pointer presence; ownership of
    // the completed IOS buffer is the caller's responsibility.
    let report = unsafe { core::slice::from_raw_parts(bytes, GC_REPORT_BYTES) };
    let Ok(ports) = decode_usb_gamecube_adapter_report(report) else {
        return -1;
    };
    ports
        .iter()
        .enumerate()
        .fold(0, |mask, (port, state)| mask | (i32::from(state.connected) << port))
}

#[panic_handler]
fn panic(_: &core::panic::PanicInfo<'_>) -> ! {
    loop {
        core::hint::spin_loop();
    }
}
