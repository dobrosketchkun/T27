//! T27 core: balanced-ternary values and instruction encoding.
//!
//! Deliberately pure — no I/O, no devices, no allocation policy — so the WASM
//! build and the differential tests can use it standalone. See LAYOUT.md §8.

pub mod generated {
    pub mod isa;
}

pub use generated::isa;

mod insn;
pub mod reference;
mod ternary;

pub use insn::*;
pub use ternary::*;
