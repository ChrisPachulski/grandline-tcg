//! Grandline rules core in Rust. The Python engine (engine/engine2) is the reference: the same card and
//! effect data, the same state JSON after every action (engine/replay.py state_digest), the same order of
//! legal actions, the same seeded shuffles.

pub mod ai;
pub mod alloc;
pub mod arena;
pub mod core;
pub mod data;
pub mod flow;
pub mod game;
pub mod net;
pub mod ops;
pub mod pyrand;
pub mod review;
pub mod serve;
pub mod state;
pub mod strong;
pub mod value;
pub mod web;
