#![no_std]

use sha2::{Digest, Sha256};

#[no_mangle]
pub static mut BUF: [u8; 65536] = [0; 65536];

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    core::arch::wasm32::unreachable()
}

#[no_mangle]
pub extern "C" fn sha256_hex(len: usize) -> usize {
    let buf = unsafe { &mut *core::ptr::addr_of_mut!(BUF) };
    let digest = Sha256::digest(&buf[..len]);
    const HEX: &[u8; 16] = b"0123456789abcdef";
    for (i, b) in digest.iter().enumerate() {
        buf[2 * i] = HEX[(b >> 4) as usize];
        buf[2 * i + 1] = HEX[(b & 15) as usize];
    }
    64
}
