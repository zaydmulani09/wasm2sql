#![no_std]

use miniz_oxide::inflate::core::{decompress, inflate_flags, DecompressorOxide};
use miniz_oxide::inflate::TINFLStatus;
use core::mem::MaybeUninit;

#[no_mangle]
pub static mut BUF: [u8; 65536] = [0; 65536];

static mut OUT: [u8; 65536] = [0; 65536];
static mut STATE: MaybeUninit<DecompressorOxide> = MaybeUninit::zeroed();

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    core::arch::wasm32::unreachable()
}

fn gzip_body(data: &[u8]) -> Option<&[u8]> {
    if data.len() < 18 || data[0] != 0x1f || data[1] != 0x8b || data[2] != 8 {
        return None;
    }
    let flags = data[3];
    let mut p = 10;
    if flags & 4 != 0 {
        let xlen = data[p] as usize | (data[p + 1] as usize) << 8;
        p += 2 + xlen;
    }
    if flags & 8 != 0 {
        while *data.get(p)? != 0 {
            p += 1;
        }
        p += 1;
    }
    if flags & 16 != 0 {
        while *data.get(p)? != 0 {
            p += 1;
        }
        p += 1;
    }
    if flags & 2 != 0 {
        p += 2;
    }
    data.get(p..data.len() - 8)
}

#[no_mangle]
pub extern "C" fn gunzip(len: usize) -> usize {
    let buf = unsafe { &mut *core::ptr::addr_of_mut!(BUF) };
    let out = unsafe { &mut *core::ptr::addr_of_mut!(OUT) };
    let state = unsafe { (*core::ptr::addr_of_mut!(STATE)).assume_init_mut() };
    let body = match gzip_body(&buf[..len]) {
        Some(b) => b,
        None => return 0,
    };
    state.init();
    let flags = inflate_flags::TINFL_FLAG_USING_NON_WRAPPING_OUTPUT_BUF;
    let (status, _, written) = decompress(state, body, out, 0, flags);
    if status != TINFLStatus::Done {
        return 0;
    }
    buf[..written].copy_from_slice(&out[..written]);
    written
}
