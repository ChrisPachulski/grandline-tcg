//! The engine as a library with a C interface, for a WebAssembly build: the page hands over the data files once,
//! then sends protocol request lines and reads reply lines, the same ones `grandline-engine serve` answers.
//!
//!   gl_alloc(len) -> ptr            room for len bytes the page fills
//!   gl_free(ptr, len)
//!   gl_load(ptr, len) -> 1 | 0      the document `grandline-engine bundle` prints
//!   gl_request(ptr, len) -> ptr     one request line; the reply's bytes, gl_reply_len() long, valid until the next call
//!   gl_digest(ptr, len) -> ptr      a game id; that game's state digest, read like a reply
//!
//! A WebAssembly build imports one function, env.gl_now() -> seconds on a clock that only moves forward (the
//! AI's time limits); a host that always answers 0 leaves the AI bound by its counts alone.

use crate::data;
use crate::serve::{reply, Server};
use crate::value::*;
use std::cell::RefCell;

thread_local! {
    static SERVER: RefCell<Server> = RefCell::new(Server::default());
    static REPLY: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
}

/// Load the data files from the bundle document's text. False when the text is not such a document.
pub fn load_bundle(text: &str) -> bool {
    if data::loaded() {
        return true;
    }
    let doc = match try_parse(text) {
        Some(d) if d.is_dict() && d.g("cards").is_list() && d.g("specs").is_list() => d,
        _ => return false,
    };
    data::load(&data::from_bundle(&doc), std::path::PathBuf::new());
    true
}

/// The state digest of a game by its id ("" when there is no such game): what engine/replay.py's state_digest
/// gives for the same state. Not part of the protocol; for checking one build of the engine against another.
pub fn digest(game: &str) -> String {
    SERVER.with(|s| s.borrow().digest(game))
}

/// One protocol request line in, its reply line out.
pub fn request(line: &str) -> String {
    SERVER.with(|s| dumps_wire(&reply(&mut s.borrow_mut(), line)))
}

#[no_mangle]
pub extern "C" fn gl_alloc(len: usize) -> *mut u8 {
    let mut buf = Vec::<u8>::with_capacity(len.max(1));
    let ptr = buf.as_mut_ptr();
    std::mem::forget(buf);
    ptr
}

/// # Safety
/// ptr and len must come from one gl_alloc call.
#[no_mangle]
pub unsafe extern "C" fn gl_free(ptr: *mut u8, len: usize) {
    drop(Vec::from_raw_parts(ptr, 0, len.max(1)));
}

/// # Safety
/// ptr must point at len bytes of UTF-8.
#[no_mangle]
pub unsafe extern "C" fn gl_load(ptr: *const u8, len: usize) -> i32 {
    match std::str::from_utf8(std::slice::from_raw_parts(ptr, len)) {
        Ok(text) => load_bundle(text) as i32,
        Err(_) => 0,
    }
}

/// # Safety
/// ptr must point at len bytes of UTF-8.
#[no_mangle]
pub unsafe extern "C" fn gl_request(ptr: *const u8, len: usize) -> *const u8 {
    let line = std::str::from_utf8(std::slice::from_raw_parts(ptr, len)).unwrap_or("");
    let out = request(line);
    REPLY.with(|r| {
        *r.borrow_mut() = out.into_bytes();
        r.borrow().as_ptr()
    })
}

/// # Safety
/// ptr must point at len bytes of UTF-8: a game id. The digest's bytes are read like a reply's.
#[no_mangle]
pub unsafe extern "C" fn gl_digest(ptr: *const u8, len: usize) -> *const u8 {
    let game = std::str::from_utf8(std::slice::from_raw_parts(ptr, len)).unwrap_or("");
    let out = digest(game);
    REPLY.with(|r| {
        *r.borrow_mut() = out.into_bytes();
        r.borrow().as_ptr()
    })
}

#[no_mangle]
pub extern "C" fn gl_reply_len() -> usize {
    REPLY.with(|r| r.borrow().len())
}
