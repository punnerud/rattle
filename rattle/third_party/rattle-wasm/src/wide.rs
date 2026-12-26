// Modified for RattleForge: 128-bit minimum and maximum, and casts from 128 bits to floats that round once.
// See RATTLEFORGE-CHANGES.md.

use crate::casts::CastKind;
use crate::classes::{Class, Scalar, is_signed, is_wide, scalar_class};
use crate::compiler::{Addr, Compiler, Lower, Slot, no};
use crate::wasm::code::{ValType, op};
use layout::Concrete;
use mir::{BinaryOp, IntTy, Local, Operand, UnaryOp, WideOp};

impl<'p> Compiler<'p> {
    pub fn halves(&mut self, source: Operand) -> Lower<(u32, u32)> {
        let low = self.temp(ValType::I64);
        let high = self.temp(ValType::I64);
        match source {
            Operand::Constant(_, bits) => {
                self.f.code.i64_const(bits as i64);
                self.f.code.local_set(low);
                self.f.code.i64_const(0);
                self.f.code.local_set(high);
            }
            Operand::WideConstant(_, bits) => {
                self.f.code.i64_const(bits as u64 as i64);
                self.f.code.local_set(low);
                self.f.code.i64_const((bits >> 64) as u64 as i64);
                self.f.code.local_set(high);
            }
            Operand::Copy(_) => {
                let from = self.address(source)?;
                let offset = self.push_base(from);
                self.f.code.memory(op::I64_LOAD, offset);
                self.f.code.local_set(low);
                let offset = self.push_base(from);
                self.f.code.memory(op::I64_LOAD, offset + 8);
                self.f.code.local_set(high);
            }
        }
        Ok((low, high))
    }

    fn store_halves(&mut self, to: Addr, low: u32, high: u32) {
        let offset = self.push_base(to);
        self.f.code.local_get(low);
        self.f.code.memory(op::I64_STORE, offset);
        let offset = self.push_base(to);
        self.f.code.local_get(high);
        self.f.code.memory(op::I64_STORE, offset + 8);
    }

    fn wide_target(&self, slot: Slot) -> Lower<Addr> {
        match slot.class {
            Class::Memory => Ok(Addr::Frame(slot.index)),
            _ => no("a 128-bit value is assigned to a scalar"),
        }
    }

    fn push_less(&mut self, a: (u32, u32), b: (u32, u32), signed: bool) {
        self.f.code.local_get(a.1);
        self.f.code.local_get(b.1);
        self.f.code.op(if signed { op::I64_LT_S } else { op::I64_LT_U });
        self.f.code.local_get(a.1);
        self.f.code.local_get(b.1);
        self.f.code.op(op::I64_EQ);
        self.f.code.local_get(a.0);
        self.f.code.local_get(b.0);
        self.f.code.op(op::I64_LT_U);
        self.f.code.op(op::I32_AND);
        self.f.code.op(op::I32_OR);
    }

    pub fn wide_binary(
        &mut self,
        operator: BinaryOp,
        scalar: Scalar,
        left: Operand,
        right: Operand,
        slot: Slot,
        target: Local,
    ) -> Lower<()> {
        let signed = is_signed(scalar);
        let a = self.halves(left)?;
        match operator {
            BinaryOp::Shl(_) | BinaryOp::Shr(_) => {
                let to = self.wide_target(slot)?;
                self.f.code.local_get(a.0);
                self.f.code.local_get(a.1);
                self.push_amount(right, true, 128)?;
                let helper = match (operator, signed) {
                    (BinaryOp::Shl(_), _) => self.runtime.shl_wide,
                    (_, true) => self.runtime.sar_wide,
                    (_, false) => self.runtime.shr_wide,
                };
                self.call_slot(helper);
                self.f.code.local_set(a.1);
                self.f.code.local_set(a.0);
                self.store_halves(to, a.0, a.1);
                return Ok(());
            }
            _ => {}
        }
        let b = self.halves(right)?;
        match operator {
            BinaryOp::Eq | BinaryOp::Ne => {
                self.f.code.local_get(a.0);
                self.f.code.local_get(b.0);
                self.f.code.op(op::I64_XOR);
                self.f.code.local_get(a.1);
                self.f.code.local_get(b.1);
                self.f.code.op(op::I64_XOR);
                self.f.code.op(op::I64_OR);
                self.f.code.op(op::I64_EQZ);
                if operator == BinaryOp::Ne {
                    self.f.code.op(op::I32_EQZ);
                }
                self.finish(target, Class::I32)
            }
            BinaryOp::Lt => {
                self.push_less(a, b, signed);
                self.finish(target, Class::I32)
            }
            BinaryOp::Gt => {
                self.push_less(b, a, signed);
                self.finish(target, Class::I32)
            }
            BinaryOp::Le => {
                self.push_less(b, a, signed);
                self.f.code.op(op::I32_EQZ);
                self.finish(target, Class::I32)
            }
            BinaryOp::Ge => {
                self.push_less(a, b, signed);
                self.f.code.op(op::I32_EQZ);
                self.finish(target, Class::I32)
            }
            BinaryOp::ThreeWay => {
                self.push_less(b, a, signed);
                self.push_less(a, b, signed);
                self.f.code.op(op::I32_SUB);
                self.finish(target, Class::I32)
            }
            BinaryOp::Add(mode) | BinaryOp::Sub(mode) => {
                if mode == mir::Mode::Saturating {
                    return no("a saturating 128-bit sum");
                }
                let to = self.wide_target(slot)?;
                let is_add = matches!(operator, BinaryOp::Add(_));
                let low = self.temp(ValType::I64);
                self.f.code.local_get(a.0);
                self.f.code.local_get(b.0);
                self.f.code.op(if is_add { op::I64_ADD } else { op::I64_SUB });
                self.f.code.local_set(low);
                self.f.code.local_get(a.1);
                self.f.code.local_get(b.1);
                self.f.code.op(if is_add { op::I64_ADD } else { op::I64_SUB });
                if is_add {
                    self.f.code.local_get(low);
                    self.f.code.local_get(a.0);
                } else {
                    self.f.code.local_get(a.0);
                    self.f.code.local_get(b.0);
                }
                self.f.code.op(op::I64_LT_U);
                self.f.code.op(op::I64_EXTEND_I32_U);
                self.f.code.op(if is_add { op::I64_ADD } else { op::I64_SUB });
                self.f.code.local_set(a.1);
                self.store_halves(to, low, a.1);
                Ok(())
            }
            BinaryOp::Mul(mode) => {
                if mode == mir::Mode::Saturating {
                    return no("a saturating 128-bit product");
                }
                let to = self.wide_target(slot)?;
                self.f.code.local_get(a.0);
                self.f.code.local_get(a.1);
                self.f.code.local_get(b.0);
                self.f.code.local_get(b.1);
                self.call_slot(self.runtime.mul_wide);
                self.f.code.local_set(a.1);
                self.f.code.local_set(a.0);
                self.store_halves(to, a.0, a.1);
                Ok(())
            }
            BinaryOp::BitAnd | BinaryOp::BitOr | BinaryOp::BitXor | BinaryOp::BitNand => {
                let to = self.wide_target(slot)?;
                let code = match operator {
                    BinaryOp::BitAnd | BinaryOp::BitNand => op::I64_AND,
                    BinaryOp::BitOr => op::I64_OR,
                    _ => op::I64_XOR,
                };
                self.f.code.local_get(a.0);
                self.f.code.local_get(b.0);
                self.f.code.op(code);
                if operator == BinaryOp::BitNand {
                    self.f.code.i64_const(-1);
                    self.f.code.op(op::I64_XOR);
                }
                self.f.code.local_set(a.0);
                self.f.code.local_get(a.1);
                self.f.code.local_get(b.1);
                self.f.code.op(code);
                if operator == BinaryOp::BitNand {
                    self.f.code.i64_const(-1);
                    self.f.code.op(op::I64_XOR);
                }
                self.f.code.local_set(a.1);
                self.store_halves(to, a.0, a.1);
                Ok(())
            }
            BinaryOp::Min(mir::Mode::Strict) | BinaryOp::Max(mir::Mode::Strict) => {
                let to = self.wide_target(slot)?;
                let takes_right = self.temp(ValType::I32);
                if matches!(operator, BinaryOp::Min(_)) {
                    self.push_less(b, a, signed);
                } else {
                    self.push_less(a, b, signed);
                }
                self.f.code.local_set(takes_right);
                self.f.code.local_get(b.0);
                self.f.code.local_get(a.0);
                self.f.code.local_get(takes_right);
                self.f.code.select();
                self.f.code.local_set(a.0);
                self.f.code.local_get(b.1);
                self.f.code.local_get(a.1);
                self.f.code.local_get(takes_right);
                self.f.code.select();
                self.f.code.local_set(a.1);
                self.store_halves(to, a.0, a.1);
                Ok(())
            }
            BinaryOp::Div(_) | BinaryOp::Rem(_) => {
                let to = self.wide_target(slot)?;
                let a_negative = self.temp(ValType::I32);
                let b_negative = self.temp(ValType::I32);
                if signed {
                    self.f.code.local_get(a.1);
                    self.f.code.i64_const(0);
                    self.f.code.op(op::I64_LT_S);
                    self.f.code.local_set(a_negative);
                    self.f.code.local_get(b.1);
                    self.f.code.i64_const(0);
                    self.f.code.op(op::I64_LT_S);
                    self.f.code.local_set(b_negative);
                    self.negate_when(a_negative, a.0, a.1);
                    self.negate_when(b_negative, b.0, b.1);
                }
                self.f.code.local_get(a.0);
                self.f.code.local_get(a.1);
                self.f.code.local_get(b.0);
                self.f.code.local_get(b.1);
                self.call_slot(self.runtime.divide_wide);
                let rest_high = self.temp(ValType::I64);
                let rest_low = self.temp(ValType::I64);
                self.f.code.local_set(rest_high);
                self.f.code.local_set(rest_low);
                self.f.code.local_set(a.1);
                self.f.code.local_set(a.0);
                if signed {
                    self.f.code.local_get(a_negative);
                    self.f.code.local_get(b_negative);
                    self.f.code.op(op::I32_XOR);
                    self.f.code.local_set(b_negative);
                    if operator == BinaryOp::Div(mir::Mode::Saturating) {
                        self.f.code.local_get(a.1);
                        self.f.code.i64_const(0);
                        self.f.code.op(op::I64_LT_S);
                        self.f.code.local_get(b_negative);
                        self.f.code.op(op::I32_EQZ);
                        self.f.code.op(op::I32_AND);
                        self.f.code.if_();
                        self.f.code.i64_const(-1);
                        self.f.code.local_set(a.0);
                        self.f.code.i64_const(i64::MAX);
                        self.f.code.local_set(a.1);
                        self.f.code.end();
                    }
                    self.negate_when(b_negative, a.0, a.1);
                    self.negate_when(a_negative, rest_low, rest_high);
                }
                if matches!(operator, BinaryOp::Div(_)) {
                    self.store_halves(to, a.0, a.1);
                } else {
                    self.store_halves(to, rest_low, rest_high);
                }
                Ok(())
            }
            _ => no("a 128-bit operator that has no code yet"),
        }
    }

    pub fn wide_unary(
        &mut self,
        operator: UnaryOp,
        _scalar: Scalar,
        source: Operand,
        slot: Slot,
        _target: Local,
    ) -> Lower<()> {
        let a = self.halves(source)?;
        match operator {
            UnaryOp::Not => {
                let to = self.wide_target(slot)?;
                self.f.code.local_get(a.0);
                self.f.code.i64_const(-1);
                self.f.code.op(op::I64_XOR);
                self.f.code.local_set(a.0);
                self.f.code.local_get(a.1);
                self.f.code.i64_const(-1);
                self.f.code.op(op::I64_XOR);
                self.f.code.local_set(a.1);
                self.store_halves(to, a.0, a.1);
                Ok(())
            }
            UnaryOp::Neg => {
                let to = self.wide_target(slot)?;
                let low = self.temp(ValType::I64);
                self.f.code.i64_const(0);
                self.f.code.local_get(a.0);
                self.f.code.op(op::I64_SUB);
                self.f.code.local_set(low);
                self.f.code.i64_const(0);
                self.f.code.local_get(a.1);
                self.f.code.op(op::I64_SUB);
                self.f.code.local_get(a.0);
                self.f.code.i64_const(0);
                self.f.code.op(op::I64_NE);
                self.f.code.op(op::I64_EXTEND_I32_U);
                self.f.code.op(op::I64_SUB);
                self.f.code.local_set(a.1);
                self.store_halves(to, low, a.1);
                Ok(())
            }
            UnaryOp::LeadingZeros => {
                let to = self.wide_target(slot)?;
                self.f.code.local_get(a.1);
                self.f.code.op(op::I64_CLZ);
                self.f.code.local_get(a.0);
                self.f.code.op(op::I64_CLZ);
                self.f.code.i64_const(64);
                self.f.code.op(op::I64_ADD);
                self.f.code.local_get(a.1);
                self.f.code.i64_const(0);
                self.f.code.op(op::I64_NE);
                self.f.code.select();
                self.f.code.local_set(a.0);
                self.f.code.i64_const(0);
                self.f.code.local_set(a.1);
                self.store_halves(to, a.0, a.1);
                Ok(())
            }
            UnaryOp::TrailingZeros => {
                let to = self.wide_target(slot)?;
                self.f.code.local_get(a.0);
                self.f.code.op(op::I64_CTZ);
                self.f.code.local_get(a.1);
                self.f.code.op(op::I64_CTZ);
                self.f.code.i64_const(64);
                self.f.code.op(op::I64_ADD);
                self.f.code.local_get(a.0);
                self.f.code.i64_const(0);
                self.f.code.op(op::I64_NE);
                self.f.code.select();
                self.f.code.local_set(a.0);
                self.f.code.i64_const(0);
                self.f.code.local_set(a.1);
                self.store_halves(to, a.0, a.1);
                Ok(())
            }
            UnaryOp::SwapBytes | UnaryOp::ReverseBits => {
                let to = self.wide_target(slot)?;
                let low = self.temp(ValType::I64);
                if operator == UnaryOp::SwapBytes {
                    self.swap_long(a.1);
                    self.f.code.local_set(low);
                    self.swap_long(a.0);
                } else {
                    self.reverse_long(a.1);
                    self.f.code.local_set(low);
                    self.reverse_long(a.0);
                }
                self.f.code.local_set(a.1);
                self.store_halves(to, low, a.1);
                Ok(())
            }
            UnaryOp::CountOnes => {
                let to = self.wide_target(slot)?;
                self.f.code.local_get(a.0);
                self.f.code.op(op::I64_POPCNT);
                self.f.code.local_get(a.1);
                self.f.code.op(op::I64_POPCNT);
                self.f.code.op(op::I64_ADD);
                self.f.code.local_set(a.0);
                self.f.code.i64_const(0);
                self.f.code.local_set(a.1);
                self.store_halves(to, a.0, a.1);
                Ok(())
            }
            _ => no("a 128-bit operator that has no code yet"),
        }
    }

    fn negate_when(&mut self, wanted: u32, low: u32, high: u32) {
        self.f.code.local_get(wanted);
        self.f.code.if_();
        self.f.code.i64_const(0);
        self.f.code.local_get(low);
        self.f.code.op(op::I64_SUB);
        self.f.code.local_set(low);
        self.f.code.i64_const(0);
        self.f.code.local_get(high);
        self.f.code.op(op::I64_SUB);
        self.f.code.local_get(low);
        self.f.code.i64_const(0);
        self.f.code.op(op::I64_NE);
        self.f.code.op(op::I64_EXTEND_I32_U);
        self.f.code.op(op::I64_SUB);
        self.f.code.local_set(high);
        self.f.code.end();
    }

    fn push_nearest(&mut self, a: (u32, u32), signed: bool, is_double: bool) {
        let float = if is_double { ValType::F64 } else { ValType::F32 };
        let convert = if is_double { op::F64_CONVERT_I64_U } else { op::F32_CONVERT_I64_U };
        let negative = self.temp(ValType::I32);
        if signed {
            self.f.code.local_get(a.1);
            self.f.code.i64_const(0);
            self.f.code.op(op::I64_LT_S);
            self.f.code.local_set(negative);
            self.negate_when(negative, a.0, a.1);
        }
        let leading = self.temp(ValType::I64);
        let size = self.temp(float);
        self.f.code.local_get(a.1);
        self.f.code.op(op::I64_EQZ);
        self.f.code.if_with(float);
        self.f.code.local_get(a.0);
        self.f.code.op(convert);
        self.f.code.else_();
        self.f.code.local_get(a.1);
        self.f.code.op(op::I64_CLZ);
        self.f.code.local_set(leading);
        self.f.code.local_get(a.1);
        self.f.code.local_get(leading);
        self.f.code.op(op::I64_SHL);
        self.f.code.local_get(a.0);
        self.f.code.i64_const(1);
        self.f.code.op(op::I64_SHR_U);
        self.f.code.i64_const(63);
        self.f.code.local_get(leading);
        self.f.code.op(op::I64_SUB);
        self.f.code.op(op::I64_SHR_U);
        self.f.code.op(op::I64_OR);
        self.f.code.local_get(a.0);
        self.f.code.local_get(leading);
        self.f.code.op(op::I64_SHL);
        self.f.code.i64_const(0);
        self.f.code.op(op::I64_NE);
        self.f.code.op(op::I64_EXTEND_I32_U);
        self.f.code.op(op::I64_OR);
        self.f.code.op(convert);
        self.f.code.i64_const(if is_double { 1023 + 64 } else { 127 + 64 });
        self.f.code.local_get(leading);
        self.f.code.op(op::I64_SUB);
        self.f.code.i64_const(if is_double { 52 } else { 23 });
        self.f.code.op(op::I64_SHL);
        if is_double {
            self.f.code.op(op::F64_REINTERPRET_I64);
            self.f.code.op(op::F64_MUL);
        } else {
            self.f.code.op(op::I32_WRAP_I64);
            self.f.code.op(op::F32_REINTERPRET_I32);
            self.f.code.op(op::F32_MUL);
        }
        self.f.code.end();
        if signed {
            self.f.code.local_set(size);
            self.f.code.local_get(size);
            self.f.code.op(if is_double { op::F64_NEG } else { op::F32_NEG });
            self.f.code.local_get(size);
            self.f.code.local_get(negative);
            self.f.code.select();
        }
    }

    pub fn wide_cast(
        &mut self,
        kind: CastKind,
        origin: Scalar,
        goal: Scalar,
        source: Operand,
        slot: Slot,
        target: Local,
    ) -> Lower<()> {
        if kind == CastKind::Bits {
            return no("a 128-bit cast of this kind");
        }
        if kind == CastKind::Rounding && (is_wide(goal) || !matches!(goal, Scalar::Float(_))) {
            return no("a 128-bit cast of this kind");
        }
        if is_wide(origin) && is_wide(goal) {
            if kind == CastKind::Saturating {
                return no("a saturating 128-bit cast");
            }
            return self.assign_operand(slot, target, source);
        }
        if is_wide(goal) {
            let to = self.wide_target(slot)?;
            let low = self.temp(ValType::I64);
            let high = self.temp(ValType::I64);
            let signed = match origin {
                Scalar::Int(int) => int.is_signed(),
                Scalar::Bool => false,
                _ => return no("a cast to 128 bits from this type"),
            };
            if kind == CastKind::Saturating && signed && !is_signed(goal) {
                return no("a saturating 128-bit cast");
            }
            let class = self.push(source)?;
            match class {
                Class::I32 => self.f.code.op(if signed {
                    op::I64_EXTEND_I32_S
                } else {
                    op::I64_EXTEND_I32_U
                }),
                Class::I64 => {}
                _ => return no("a cast to 128 bits from this type"),
            }
            self.f.code.local_set(low);
            if signed {
                self.f.code.local_get(low);
                self.f.code.i64_const(63);
                self.f.code.op(op::I64_SHR_S);
            } else {
                self.f.code.i64_const(0);
            }
            self.f.code.local_set(high);
            self.store_halves(to, low, high);
            return Ok(());
        }
        if kind == CastKind::Saturating {
            return no("a saturating 128-bit cast");
        }
        let a = self.halves(source)?;
        match goal {
            Scalar::Int(int) => {
                self.f.code.local_get(a.0);
                if int.width() < 64 {
                    self.f.code.op(op::I32_WRAP_I64);
                    self.canonical(goal);
                }
                self.finish(target, scalar_class(goal))
            }
            Scalar::Float(format) => {
                if kind == CastKind::Truncating {
                    return no("a truncating 128-bit cast to a float");
                }
                self.push_nearest(a, is_signed(origin), matches!(format, mir::Format::Binary64));
                self.finish(target, scalar_class(goal))
            }
            _ => no("a cast from 128 bits to this type"),
        }
    }

    pub fn wide_op_long(
        &mut self,
        operation: WideOp,
        int: IntTy,
        sources: &Vec<Operand>,
        to: Addr,
        first: (u64, Concrete),
        second: (u64, Concrete),
    ) -> Lower<()> {
        if sources.len() != 2 {
            return no("a 128-bit wide operation with extra operands");
        }
        let signed = int.is_signed();
        let a = self.halves(sources[0])?;
        let b = self.halves(sources[1])?;
        let low = self.temp(ValType::I64);
        let high = self.temp(ValType::I64);
        let middle = self.temp(ValType::I64);
        let flag = self.temp(ValType::I32);
        match operation {
            WideOp::OverflowingAdd => {
                self.f.code.local_get(a.0);
                self.f.code.local_get(b.0);
                self.f.code.op(op::I64_ADD);
                self.f.code.local_set(low);
                self.f.code.local_get(a.1);
                self.f.code.local_get(b.1);
                self.f.code.op(op::I64_ADD);
                self.f.code.local_tee(middle);
                self.f.code.local_get(low);
                self.f.code.local_get(a.0);
                self.f.code.op(op::I64_LT_U);
                self.f.code.op(op::I64_EXTEND_I32_U);
                self.f.code.op(op::I64_ADD);
                self.f.code.local_set(high);
                if signed {
                    self.f.code.local_get(a.1);
                    self.f.code.local_get(high);
                    self.f.code.op(op::I64_XOR);
                    self.f.code.local_get(b.1);
                    self.f.code.local_get(high);
                    self.f.code.op(op::I64_XOR);
                    self.f.code.op(op::I64_AND);
                    self.f.code.i64_const(0);
                    self.f.code.op(op::I64_LT_S);
                } else {
                    self.f.code.local_get(middle);
                    self.f.code.local_get(a.1);
                    self.f.code.op(op::I64_LT_U);
                    self.f.code.local_get(high);
                    self.f.code.local_get(middle);
                    self.f.code.op(op::I64_LT_U);
                    self.f.code.op(op::I32_OR);
                }
                self.f.code.local_set(flag);
            }
            WideOp::OverflowingSub => {
                self.f.code.local_get(a.0);
                self.f.code.local_get(b.0);
                self.f.code.op(op::I64_SUB);
                self.f.code.local_set(low);
                self.f.code.local_get(a.1);
                self.f.code.local_get(b.1);
                self.f.code.op(op::I64_SUB);
                self.f.code.local_get(a.0);
                self.f.code.local_get(b.0);
                self.f.code.op(op::I64_LT_U);
                self.f.code.op(op::I64_EXTEND_I32_U);
                self.f.code.op(op::I64_SUB);
                self.f.code.local_set(high);
                if signed {
                    self.f.code.local_get(a.1);
                    self.f.code.local_get(b.1);
                    self.f.code.op(op::I64_XOR);
                    self.f.code.local_get(a.1);
                    self.f.code.local_get(high);
                    self.f.code.op(op::I64_XOR);
                    self.f.code.op(op::I64_AND);
                    self.f.code.i64_const(0);
                    self.f.code.op(op::I64_LT_S);
                } else {
                    self.push_less(a, b, false);
                }
                self.f.code.local_set(flag);
            }
            WideOp::OverflowingMul => {
                if signed {
                    return no("a checked product of signed 128-bit integers");
                }
                self.f.code.local_get(a.0);
                self.f.code.local_get(a.1);
                self.f.code.local_get(b.0);
                self.f.code.local_get(b.1);
                self.call_slot(self.runtime.mul_wide);
                self.f.code.local_set(high);
                self.f.code.local_set(low);
                self.f.code.local_get(a.1);
                self.f.code.i64_const(0);
                self.f.code.op(op::I64_NE);
                self.f.code.local_get(b.1);
                self.f.code.i64_const(0);
                self.f.code.op(op::I64_NE);
                self.f.code.op(op::I32_AND);
                self.f.code.local_get(a.1);
                self.f.code.local_get(b.0);
                self.call_slot(self.runtime.mul_high);
                self.f.code.local_get(a.0);
                self.f.code.local_get(b.1);
                self.call_slot(self.runtime.mul_high);
                self.f.code.op(op::I64_OR);
                self.f.code.i64_const(0);
                self.f.code.op(op::I64_NE);
                self.f.code.op(op::I32_OR);
                self.f.code.local_get(a.0);
                self.f.code.local_get(b.0);
                self.call_slot(self.runtime.mul_high);
                self.f.code.local_get(a.1);
                self.f.code.local_get(b.0);
                self.f.code.op(op::I64_MUL);
                self.f.code.local_tee(middle);
                self.f.code.op(op::I64_ADD);
                self.f.code.local_tee(a.1);
                self.f.code.local_get(middle);
                self.f.code.op(op::I64_LT_U);
                self.f.code.op(op::I32_OR);
                self.f.code.local_get(a.1);
                self.f.code.local_get(a.0);
                self.f.code.local_get(b.1);
                self.f.code.op(op::I64_MUL);
                self.f.code.local_tee(middle);
                self.f.code.op(op::I64_ADD);
                self.f.code.local_get(middle);
                self.f.code.op(op::I64_LT_U);
                self.f.code.op(op::I32_OR);
                self.f.code.local_set(flag);
            }
            _ => return no("a 128-bit widening product"),
        }
        let at = self.offset(to, first.0 as u32);
        self.store_halves(at, low, high);
        let store = match self.scalar(second.1) {
            Ok(scalar) => self.store_op(scalar)?,
            Err(reason) => return Err(reason),
        };
        let at = self.offset(to, second.0 as u32);
        let offset = self.push_base(at);
        self.f.code.local_get(flag);
        self.f.code.memory(store, offset);
        Ok(())
    }
}
