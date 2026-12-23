//! A small-object allocator for the engine's many short-lived values: per-thread free lists by size class
//! over chunks taken from the system allocator. Larger or over-aligned requests go straight to the system.
//! Memory in the lists is reused, never returned.

use std::alloc::{GlobalAlloc, Layout, System};
use std::cell::Cell;
use std::ptr::null_mut;

const CLASSES: usize = 33; // 16-byte steps up to 512 bytes
const CHUNK: usize = 256 * 1024;

thread_local! {
    static FREE: [Cell<*mut u8>; CLASSES] = const { [const { Cell::new(null_mut()) }; CLASSES] };
    static BUMP: Cell<(*mut u8, usize)> = const { Cell::new((null_mut(), 0)) };
}

pub struct Pool;

fn class_of(layout: &Layout) -> Option<usize> {
    if layout.size() <= 512 && layout.align() <= 16 {
        Some((layout.size() + 15) / 16)
    } else {
        None
    }
}

unsafe impl GlobalAlloc for Pool {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        let class = match class_of(&layout) {
            Some(c) => c,
            None => return System.alloc(layout),
        };
        let reused = FREE.try_with(|free| {
            let head = free[class].get();
            if !head.is_null() {
                free[class].set(*(head as *mut *mut u8));
            }
            head
        });
        match reused {
            Ok(p) if !p.is_null() => p,
            Ok(_) => {
                let size = class.max(1) * 16;
                BUMP.with(|b| {
                    let (mut at, mut left) = b.get();
                    if left < size {
                        at = System.alloc(Layout::from_size_align_unchecked(CHUNK, 16));
                        if at.is_null() {
                            return at;
                        }
                        left = CHUNK;
                    }
                    b.set((at.add(size), left - size));
                    at
                })
            }
            Err(_) => System.alloc(Layout::from_size_align_unchecked(class.max(1) * 16, 16)),
        }
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        let class = match class_of(&layout) {
            Some(c) => c,
            None => return System.dealloc(ptr, layout),
        };
        // a block freed while the thread shuts down is leaked rather than touched
        let _ = FREE.try_with(|free| {
            *(ptr as *mut *mut u8) = free[class].get();
            free[class].set(ptr);
        });
    }

    unsafe fn realloc(&self, ptr: *mut u8, layout: Layout, new_size: usize) -> *mut u8 {
        let new_layout = Layout::from_size_align_unchecked(new_size, layout.align());
        match (class_of(&layout), class_of(&new_layout)) {
            (None, None) => System.realloc(ptr, layout, new_size),
            (Some(a), Some(b)) if a == b => ptr,
            _ => {
                let fresh = self.alloc(new_layout);
                if !fresh.is_null() {
                    std::ptr::copy_nonoverlapping(ptr, fresh, layout.size().min(new_size));
                    self.dealloc(ptr, layout);
                }
                fresh
            }
        }
    }
}
