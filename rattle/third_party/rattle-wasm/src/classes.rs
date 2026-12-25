use crate::wasm::code::{ValType, op};
use mir::{Format, IntTy, Ty};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Class {
    Zero,
    I32,
    I64,
    F32,
    F64,
    Memory,
}

impl Class {
    pub fn val_type(self) -> Option<ValType> {
        match self {
            Class::I32 => Some(ValType::I32),
            Class::I64 => Some(ValType::I64),
            Class::F32 => Some(ValType::F32),
            Class::F64 => Some(ValType::F64),
            Class::Zero | Class::Memory => None,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Info {
    pub class: Class,
    pub size: u64,
    pub align: u64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Scalar {
    Unit,
    Bool,
    Int(IntTy),
    Pointer,
    Float(Format),
}

pub fn scalar_of(ty: Ty) -> Option<Scalar> {
    match ty {
        Ty::Unit => Some(Scalar::Unit),
        Ty::Bool => Some(Scalar::Bool),
        Ty::Usize => Some(Scalar::Int(IntTy::U64)),
        Ty::Isize => Some(Scalar::Int(IntTy::I64)),
        Ty::RawPointer | Ty::NonNull => Some(Scalar::Pointer),
        Ty::Int(int) => Some(Scalar::Int(int)),
        Ty::Float(format) | Ty::MaybeNan(format) => Some(Scalar::Float(format)),
        Ty::Term(_) => None,
    }
}

pub fn scalar_class(scalar: Scalar) -> Class {
    match scalar {
        Scalar::Unit => Class::Zero,
        Scalar::Bool => Class::I32,
        Scalar::Int(int) => {
            if int.width() <= 32 {
                Class::I32
            } else if int.width() == 64 {
                Class::I64
            } else {
                Class::Memory
            }
        }
        Scalar::Pointer => Class::I64,
        Scalar::Float(Format::Binary32) => Class::F32,
        Scalar::Float(Format::Binary64) => Class::F64,
    }
}

pub fn scalar_bytes(scalar: Scalar) -> u64 {
    match scalar {
        Scalar::Unit => 0,
        Scalar::Bool => 1,
        Scalar::Int(int) => (int.width() / 8) as u64,
        Scalar::Pointer => 8,
        Scalar::Float(Format::Binary32) => 4,
        Scalar::Float(Format::Binary64) => 8,
    }
}

pub fn load_op(scalar: Scalar) -> Option<u8> {
    match scalar {
        Scalar::Bool => Some(op::I32_LOAD8_U),
        Scalar::Int(IntTy::U8) => Some(op::I32_LOAD8_U),
        Scalar::Int(IntTy::I8) => Some(op::I32_LOAD8_S),
        Scalar::Int(IntTy::U16) => Some(op::I32_LOAD16_U),
        Scalar::Int(IntTy::I16) => Some(op::I32_LOAD16_S),
        Scalar::Int(IntTy::U32) | Scalar::Int(IntTy::I32) => Some(op::I32_LOAD),
        Scalar::Int(IntTy::U64) | Scalar::Int(IntTy::I64) | Scalar::Pointer => Some(op::I64_LOAD),
        Scalar::Float(Format::Binary32) => Some(op::F32_LOAD),
        Scalar::Float(Format::Binary64) => Some(op::F64_LOAD),
        Scalar::Unit | Scalar::Int(IntTy::U128) | Scalar::Int(IntTy::I128) => None,
    }
}

pub fn store_op(scalar: Scalar) -> Option<u8> {
    match scalar {
        Scalar::Bool | Scalar::Int(IntTy::U8) | Scalar::Int(IntTy::I8) => Some(op::I32_STORE8),
        Scalar::Int(IntTy::U16) | Scalar::Int(IntTy::I16) => Some(op::I32_STORE16),
        Scalar::Int(IntTy::U32) | Scalar::Int(IntTy::I32) => Some(op::I32_STORE),
        Scalar::Int(IntTy::U64) | Scalar::Int(IntTy::I64) | Scalar::Pointer => Some(op::I64_STORE),
        Scalar::Float(Format::Binary32) => Some(op::F32_STORE),
        Scalar::Float(Format::Binary64) => Some(op::F64_STORE),
        Scalar::Unit | Scalar::Int(IntTy::U128) | Scalar::Int(IntTy::I128) => None,
    }
}

pub fn is_wide(scalar: Scalar) -> bool {
    matches!(scalar, Scalar::Int(IntTy::U128) | Scalar::Int(IntTy::I128))
}

pub fn is_signed(scalar: Scalar) -> bool {
    match scalar {
        Scalar::Int(int) => int.is_signed(),
        _ => false,
    }
}

pub fn int_width(scalar: Scalar) -> u32 {
    match scalar {
        Scalar::Bool => 1,
        Scalar::Int(int) => int.width(),
        Scalar::Pointer => 64,
        _ => 0,
    }
}
