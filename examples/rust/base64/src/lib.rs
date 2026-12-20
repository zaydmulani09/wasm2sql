#![no_std]

use base64::engine::general_purpose::STANDARD;
use base64::Engine;

#[no_mangle]
pub static mut BUF: [u8; 65536] = [0; 65536];

static mut OUT: [u8; 65536] = [0; 65536];

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    core::arch::wasm32::unreachable()
}

#[no_mangle]
pub extern "C" fn b64encode(len: usize) -> usize {
    let buf = unsafe { &mut *core::ptr::addr_of_mut!(BUF) };
    let out = unsafe { &mut *core::ptr::addr_of_mut!(OUT) };
    let n = STANDARD.encode_slice(&buf[..len], &mut out[..]).unwrap_or(0);
    buf[..n].copy_from_slice(&out[..n]);
    n
}

#[no_mangle]
pub extern "C" fn b64decode(len: usize) -> usize {
    let buf = unsafe { &mut *core::ptr::addr_of_mut!(BUF) };
    let out = unsafe { &mut *core::ptr::addr_of_mut!(OUT) };
    let n = STANDARD.decode_slice(&buf[..len], &mut out[..]).unwrap_or(0);
    buf[..n].copy_from_slice(&out[..n]);
    n
}
