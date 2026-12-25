use crate::classes::{Class, Scalar, is_wide, scalar_class};
use crate::compiler::{Compiler, IMPORT_REMAINDER, Lower, no};
use crate::wasm::code::{ValType, op};
use mir::{BinaryOp, Format, IntTy, Mode, Operand, Rounding, UnaryOp};

#[derive(Clone, Copy)]
struct Ops {
    add: u8,
    sub: u8,
    mul: u8,
    div_s: u8,
    div_u: u8,
    rem_s: u8,
    rem_u: u8,
    and: u8,
    or: u8,
    xor: u8,
    shl: u8,
    shr_s: u8,
    shr_u: u8,
    rotl: u8,
    rotr: u8,
    eq: u8,
    ne: u8,
    lt_s: u8,
    lt_u: u8,
    le_s: u8,
    le_u: u8,
    gt_s: u8,
    gt_u: u8,
    ge_s: u8,
    ge_u: u8,
    clz: u8,
    ctz: u8,
    popcnt: u8,
}

const OPS32: Ops = Ops {
    add: op::I32_ADD,
    sub: op::I32_SUB,
    mul: op::I32_MUL,
    div_s: op::I32_DIV_S,
    div_u: op::I32_DIV_U,
    rem_s: op::I32_REM_S,
    rem_u: op::I32_REM_U,
    and: op::I32_AND,
    or: op::I32_OR,
    xor: op::I32_XOR,
    shl: op::I32_SHL,
    shr_s: op::I32_SHR_S,
    shr_u: op::I32_SHR_U,
    rotl: op::I32_ROTL,
    rotr: op::I32_ROTR,
    eq: op::I32_EQ,
    ne: op::I32_NE,
    lt_s: op::I32_LT_S,
    lt_u: op::I32_LT_U,
    le_s: op::I32_LE_S,
    le_u: op::I32_LE_U,
    gt_s: op::I32_GT_S,
    gt_u: op::I32_GT_U,
    ge_s: op::I32_GE_S,
    ge_u: op::I32_GE_U,
    clz: op::I32_CLZ,
    ctz: op::I32_CTZ,
    popcnt: op::I32_POPCNT,
};

const OPS64: Ops = Ops {
    add: op::I64_ADD,
    sub: op::I64_SUB,
    mul: op::I64_MUL,
    div_s: op::I64_DIV_S,
    div_u: op::I64_DIV_U,
    rem_s: op::I64_REM_S,
    rem_u: op::I64_REM_U,
    and: op::I64_AND,
    or: op::I64_OR,
    xor: op::I64_XOR,
    shl: op::I64_SHL,
    shr_s: op::I64_SHR_S,
    shr_u: op::I64_SHR_U,
    rotl: op::I64_ROTL,
    rotr: op::I64_ROTR,
    eq: op::I64_EQ,
    ne: op::I64_NE,
    lt_s: op::I64_LT_S,
    lt_u: op::I64_LT_U,
    le_s: op::I64_LE_S,
    le_u: op::I64_LE_U,
    gt_s: op::I64_GT_S,
    gt_u: op::I64_GT_U,
    ge_s: op::I64_GE_S,
    ge_u: op::I64_GE_U,
    clz: op::I64_CLZ,
    ctz: op::I64_CTZ,
    popcnt: op::I64_POPCNT,
};

fn pick(is_double: bool, double: u8, single: u8) -> u8 {
    if is_double { double } else { single }
}

fn ops(is_long: bool) -> Ops {
    if is_long { OPS64 } else { OPS32 }
}

fn long_or_short(is_long: bool) -> ValType {
    if is_long { ValType::I64 } else { ValType::I32 }
}

pub fn int_bounds(int: IntTy) -> (i64, i64) {
    let width = int.width();
    if int.is_signed() {
        if width >= 64 {
            (i64::MIN, i64::MAX)
        } else {
            (-(1i64 << (width - 1)), (1i64 << (width - 1)) - 1)
        }
    } else if width >= 64 {
        (0, -1)
    } else {
        (0, (1i64 << width) - 1)
    }
}

impl<'p> Compiler<'p> {
    fn constant(&mut self, is_long: bool, value: i64) {
        if is_long {
            self.f.code.i64_const(value);
        } else {
            self.f.code.i32_const(value as i32);
        }
    }


    pub fn compare(&mut self, operator: BinaryOp, is_long: bool, signed: bool) -> Lower<()> {
        let o = ops(is_long);
        let code = match operator {
            BinaryOp::Eq => o.eq,
            BinaryOp::Ne => o.ne,
            BinaryOp::Lt => {
                if signed { o.lt_s } else { o.lt_u }
            }
            BinaryOp::Le => {
                if signed { o.le_s } else { o.le_u }
            }
            BinaryOp::Gt => {
                if signed { o.gt_s } else { o.gt_u }
            }
            BinaryOp::Ge => {
                if signed { o.ge_s } else { o.ge_u }
            }
            _ => return no("an operator is not a comparison"),
        };
        self.f.code.op(code);
        Ok(())
    }

    pub fn three_way(&mut self, a: u32, b: u32, is_long: bool, signed: bool) {
        let o = ops(is_long);
        self.f.code.local_get(a);
        self.f.code.local_get(b);
        self.f.code.op(if signed { o.gt_s } else { o.gt_u });
        self.f.code.local_get(a);
        self.f.code.local_get(b);
        self.f.code.op(if signed { o.lt_s } else { o.lt_u });
        self.f.code.op(op::I32_SUB);
    }

    pub fn binary(
        &mut self,
        operator: BinaryOp,
        scalar: Scalar,
        left: Operand,
        right: Operand,
    ) -> Lower<()> {
        match scalar {
            Scalar::Int(int) => {
                if is_wide(scalar) {
                    return no("a 128-bit operator is read as a scalar");
                }
                self.int_binary(operator, int, left, right)
            }
            Scalar::Bool => self.bool_binary(operator, left, right),
            Scalar::Pointer => {
                self.push_class(left, Class::I64)?;
                self.push_class(right, Class::I64)?;
                match operator {
                    BinaryOp::ThreeWay => {
                        let b = self.temp(ValType::I64);
                        let a = self.temp(ValType::I64);
                        self.f.code.local_set(b);
                        self.f.code.local_set(a);
                        self.three_way(a, b, true, false);
                        Ok(())
                    }
                    _ => self.compare(operator, true, false),
                }
            }
            Scalar::Float(format) => self.float_binary(operator, format, left, right),
            Scalar::Unit => match operator {
                BinaryOp::Eq | BinaryOp::Le | BinaryOp::Ge => {
                    self.f.code.i32_const(1);
                    Ok(())
                }
                BinaryOp::Ne | BinaryOp::Lt | BinaryOp::Gt | BinaryOp::ThreeWay => {
                    self.f.code.i32_const(0);
                    Ok(())
                }
                _ => no("an operator on units"),
            },
        }
    }

    fn bool_binary(&mut self, operator: BinaryOp, left: Operand, right: Operand) -> Lower<()> {
        self.push_class(left, Class::I32)?;
        self.push_class(right, Class::I32)?;
        match operator {
            BinaryOp::BitAnd => self.f.code.op(op::I32_AND),
            BinaryOp::BitOr => self.f.code.op(op::I32_OR),
            BinaryOp::BitXor => self.f.code.op(op::I32_XOR),
            BinaryOp::BitNand => {
                self.f.code.op(op::I32_AND);
                self.f.code.op(op::I32_EQZ);
            }
            _ => return self.compare(operator, false, false),
        }
        Ok(())
    }

    pub fn push_amount(&mut self, right: Operand, is_long: bool, width: u32) -> Lower<()> {
        let ty = self.operand_type(right)?;
        let class = self.info(ty)?.class;
        match class {
            Class::I32 => {
                self.push(right)?;
                if is_long {
                    self.f.code.op(op::I64_EXTEND_I32_U);
                }
            }
            Class::I64 => {
                self.push(right)?;
                if !is_long {
                    self.f.code.op(op::I32_WRAP_I64);
                }
            }
            Class::Memory => {
                let from = self.address(right)?;
                let offset = self.push_base(from);
                if is_long {
                    self.f.code.memory(op::I64_LOAD, offset);
                } else {
                    self.f.code.memory(op::I32_LOAD, offset);
                }
            }
            _ => return no("a shift by a value that is not an integer"),
        }
        self.constant(is_long, (width - 1) as i64);
        self.f.code.op(ops(is_long).and);
        Ok(())
    }

    fn int_binary(
        &mut self,
        operator: BinaryOp,
        int: IntTy,
        left: Operand,
        right: Operand,
    ) -> Lower<()> {
        let width = int.width();
        let is_long = width == 64;
        let signed = int.is_signed();
        let scalar = Scalar::Int(int);
        let class = scalar_class(scalar);
        let o = ops(is_long);

        match operator {
            BinaryOp::Shl(_) | BinaryOp::Shr(_) | BinaryOp::RotateLeft | BinaryOp::RotateRight => {
                return self.shift(operator, int, left, right);
            }
            _ => {}
        }

        self.push_class(left, class)?;
        self.push_class(right, class)?;
        match operator {
            BinaryOp::Add(Mode::Saturating)
            | BinaryOp::Sub(Mode::Saturating)
            | BinaryOp::Mul(Mode::Saturating) => self.saturating(operator, int),
            BinaryOp::Add(_) => {
                self.f.code.op(o.add);
                self.canonical(scalar);
                Ok(())
            }
            BinaryOp::Sub(_) => {
                self.f.code.op(o.sub);
                self.canonical(scalar);
                Ok(())
            }
            BinaryOp::Mul(_) => {
                self.f.code.op(o.mul);
                self.canonical(scalar);
                Ok(())
            }
            BinaryOp::Div(mode) => {
                if !signed {
                    self.f.code.op(o.div_u);
                    self.canonical(scalar);
                    return Ok(());
                }
                let val = long_or_short(is_long);
                let (least, most) = int_bounds(int);
                let b = self.temp(val);
                let a = self.temp(val);
                self.f.code.local_set(b);
                self.f.code.local_set(a);
                self.f.code.local_get(b);
                self.constant(is_long, -1);
                self.f.code.op(o.eq);
                self.f.code.if_with(val);
                self.constant(is_long, 0);
                self.f.code.local_get(a);
                self.f.code.op(o.sub);
                if mode == Mode::Saturating {
                    self.constant(is_long, most);
                    self.f.code.local_get(a);
                    self.constant(is_long, least);
                    self.f.code.op(o.ne);
                    self.f.code.select();
                }
                self.f.code.else_();
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                self.f.code.op(o.div_s);
                self.f.code.end();
                self.canonical(scalar);
                Ok(())
            }
            BinaryOp::Rem(_) => {
                self.f.code.op(if signed { o.rem_s } else { o.rem_u });
                self.canonical(scalar);
                Ok(())
            }
            BinaryOp::Min(_) | BinaryOp::Max(_) | BinaryOp::Minimum(_) | BinaryOp::Maximum(_) => {
                let b = self.temp(long_or_short(is_long));
                let a = self.temp(long_or_short(is_long));
                self.f.code.local_set(b);
                self.f.code.local_set(a);
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                let wants_least = matches!(operator, BinaryOp::Min(_) | BinaryOp::Minimum(_));
                if wants_least {
                    self.f.code.op(if signed { o.le_s } else { o.le_u });
                } else {
                    self.f.code.op(if signed { o.ge_s } else { o.ge_u });
                }
                self.f.code.select();
                Ok(())
            }
            BinaryOp::BitAnd => {
                self.f.code.op(o.and);
                Ok(())
            }
            BinaryOp::BitOr => {
                self.f.code.op(o.or);
                Ok(())
            }
            BinaryOp::BitXor => {
                self.f.code.op(o.xor);
                Ok(())
            }
            BinaryOp::BitNand => {
                self.f.code.op(o.and);
                self.constant(is_long, -1);
                self.f.code.op(o.xor);
                self.canonical(scalar);
                Ok(())
            }
            BinaryOp::ThreeWay => {
                let b = self.temp(long_or_short(is_long));
                let a = self.temp(long_or_short(is_long));
                self.f.code.local_set(b);
                self.f.code.local_set(a);
                self.three_way(a, b, is_long, signed);
                Ok(())
            }
            BinaryOp::Eq
            | BinaryOp::Ne
            | BinaryOp::Lt
            | BinaryOp::Le
            | BinaryOp::Gt
            | BinaryOp::Ge => self.compare(operator, is_long, signed),
            _ => no("an integer operator that has no code yet"),
        }
    }

    fn shift(
        &mut self,
        operator: BinaryOp,
        int: IntTy,
        left: Operand,
        right: Operand,
    ) -> Lower<()> {
        let width = int.width();
        let is_long = width == 64;
        let scalar = Scalar::Int(int);
        let class = scalar_class(scalar);
        let o = ops(is_long);
        self.push_class(left, class)?;
        match operator {
            BinaryOp::Shl(_) => {
                self.push_amount(right, is_long, width)?;
                self.f.code.op(o.shl);
                self.canonical(scalar);
            }
            BinaryOp::Shr(_) => {
                self.push_amount(right, is_long, width)?;
                self.f.code.op(if int.is_signed() { o.shr_s } else { o.shr_u });
            }
            _ => {
                let is_left = matches!(operator, BinaryOp::RotateLeft);
                if width >= 32 {
                    self.push_amount(right, is_long, width)?;
                    self.f.code.op(if is_left { o.rotl } else { o.rotr });
                } else {
                    let mask = ((1u32 << width) - 1) as i32;
                    let amount = self.temp(ValType::I32);
                    let value = self.temp(ValType::I32);
                    self.f.code.i32_const(mask);
                    self.f.code.op(op::I32_AND);
                    self.f.code.local_set(value);
                    self.push_amount(right, false, width)?;
                    self.f.code.local_set(amount);
                    self.f.code.local_get(value);
                    self.f.code.local_get(amount);
                    self.f.code.op(if is_left { op::I32_SHL } else { op::I32_SHR_U });
                    self.f.code.local_get(value);
                    self.f.code.i32_const(width as i32);
                    self.f.code.local_get(amount);
                    self.f.code.op(op::I32_SUB);
                    self.f.code.i32_const((width - 1) as i32);
                    self.f.code.op(op::I32_AND);
                    self.f.code.op(if is_left { op::I32_SHR_U } else { op::I32_SHL });
                    self.f.code.op(op::I32_OR);
                    self.f.code.i32_const(mask);
                    self.f.code.op(op::I32_AND);
                    self.canonical(scalar);
                }
            }
        }
        Ok(())
    }

    fn clamp_long(&mut self, int: IntTy) {
        let (least, most) = int_bounds(int);
        let value = self.temp(ValType::I64);
        self.f.code.local_set(value);
        self.f.code.i64_const(most);
        self.f.code.local_get(value);
        self.f.code.local_get(value);
        self.f.code.i64_const(most);
        self.f.code.op(op::I64_GT_S);
        self.f.code.select();
        self.f.code.local_set(value);
        self.f.code.i64_const(least);
        self.f.code.local_get(value);
        self.f.code.local_get(value);
        self.f.code.i64_const(least);
        self.f.code.op(op::I64_LT_S);
        self.f.code.select();
    }

    fn saturating(&mut self, operator: BinaryOp, int: IntTy) -> Lower<()> {
        let width = int.width();
        let signed = int.is_signed();
        if width < 64 {
            let b = self.temp(ValType::I32);
            let a = self.temp(ValType::I32);
            self.f.code.local_set(b);
            self.f.code.local_set(a);
            self.f.code.local_get(a);
            self.f.code.op(if signed { op::I64_EXTEND_I32_S } else { op::I64_EXTEND_I32_U });
            self.f.code.local_get(b);
            self.f.code.op(if signed { op::I64_EXTEND_I32_S } else { op::I64_EXTEND_I32_U });
            match operator {
                BinaryOp::Add(_) => self.f.code.op(op::I64_ADD),
                BinaryOp::Sub(_) => self.f.code.op(op::I64_SUB),
                _ => self.f.code.op(op::I64_MUL),
            }
            let is_full_product = !signed && width == 32 && matches!(operator, BinaryOp::Mul(_));
            if is_full_product {
                let value = self.temp(ValType::I64);
                self.f.code.local_set(value);
                self.f.code.i64_const(0xffff_ffff);
                self.f.code.local_get(value);
                self.f.code.local_get(value);
                self.f.code.i64_const(0xffff_ffff);
                self.f.code.op(op::I64_GT_U);
                self.f.code.select();
            } else {
                self.clamp_long(int);
            }
            self.f.code.op(op::I32_WRAP_I64);
            return Ok(());
        }

        let b = self.temp(ValType::I64);
        let a = self.temp(ValType::I64);
        let r = self.temp(ValType::I64);
        self.f.code.local_set(b);
        self.f.code.local_set(a);
        match (operator, signed) {
            (BinaryOp::Add(_), false) => {
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                self.f.code.op(op::I64_ADD);
                self.f.code.local_set(r);
                self.f.code.i64_const(-1);
                self.f.code.local_get(r);
                self.f.code.local_get(r);
                self.f.code.local_get(a);
                self.f.code.op(op::I64_LT_U);
                self.f.code.select();
            }
            (BinaryOp::Sub(_), false) => {
                self.f.code.i64_const(0);
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                self.f.code.op(op::I64_SUB);
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                self.f.code.op(op::I64_LT_U);
                self.f.code.select();
            }
            (BinaryOp::Mul(_), false) => {
                self.f.code.i64_const(-1);
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                self.f.code.op(op::I64_MUL);
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                self.call_slot(self.runtime.mul_high);
                self.f.code.i64_const(0);
                self.f.code.op(op::I64_NE);
                self.f.code.select();
            }
            (BinaryOp::Add(_), true) | (BinaryOp::Sub(_), true) => {
                let is_add = matches!(operator, BinaryOp::Add(_));
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                self.f.code.op(if is_add { op::I64_ADD } else { op::I64_SUB });
                self.f.code.local_set(r);
                self.f.code.local_get(a);
                self.f.code.i64_const(63);
                self.f.code.op(op::I64_SHR_S);
                self.f.code.i64_const(i64::MAX);
                self.f.code.op(op::I64_XOR);
                self.f.code.local_get(r);
                self.f.code.local_get(a);
                self.f.code.local_get(r);
                self.f.code.op(op::I64_XOR);
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                self.f.code.op(op::I64_XOR);
                if is_add {
                    self.f.code.i64_const(-1);
                    self.f.code.op(op::I64_XOR);
                }
                self.f.code.op(op::I64_AND);
                self.f.code.i64_const(0);
                self.f.code.op(op::I64_LT_S);
                self.f.code.select();
            }
            _ => {
                let high = self.temp(ValType::I64);
                self.push_high(a, b, true);
                self.f.code.local_set(high);
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                self.f.code.op(op::I64_MUL);
                self.f.code.local_set(r);
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                self.f.code.op(op::I64_XOR);
                self.f.code.i64_const(63);
                self.f.code.op(op::I64_SHR_S);
                self.f.code.i64_const(i64::MAX);
                self.f.code.op(op::I64_XOR);
                self.f.code.local_get(r);
                self.f.code.local_get(high);
                self.f.code.local_get(r);
                self.f.code.i64_const(63);
                self.f.code.op(op::I64_SHR_S);
                self.f.code.op(op::I64_NE);
                self.f.code.select();
            }
        }
        Ok(())
    }

    fn float_binary(
        &mut self,
        operator: BinaryOp,
        format: Format,
        left: Operand,
        right: Operand,
    ) -> Lower<()> {
        let is_double = matches!(format, Format::Binary64);
        let class = if is_double { Class::F64 } else { Class::F32 };
        let val = if is_double { ValType::F64 } else { ValType::F32 };
        self.push_class(left, class)?;
        self.push_class(right, class)?;
        match operator {
            BinaryOp::Add(_) => self.f.code.op(pick(is_double, op::F64_ADD, op::F32_ADD)),
            BinaryOp::Sub(_) => self.f.code.op(pick(is_double, op::F64_SUB, op::F32_SUB)),
            BinaryOp::Mul(_) => self.f.code.op(pick(is_double, op::F64_MUL, op::F32_MUL)),
            BinaryOp::Div(_) => self.f.code.op(pick(is_double, op::F64_DIV, op::F32_DIV)),
            BinaryOp::Minimum(_) => self.f.code.op(pick(is_double, op::F64_MIN, op::F32_MIN)),
            BinaryOp::Maximum(_) => self.f.code.op(pick(is_double, op::F64_MAX, op::F32_MAX)),
            BinaryOp::CopySign => self.f.code.op(pick(is_double, op::F64_COPYSIGN, op::F32_COPYSIGN)),
            BinaryOp::Eq => self.f.code.op(pick(is_double, op::F64_EQ, op::F32_EQ)),
            BinaryOp::Ne => self.f.code.op(pick(is_double, op::F64_NE, op::F32_NE)),
            BinaryOp::Lt => self.f.code.op(pick(is_double, op::F64_LT, op::F32_LT)),
            BinaryOp::Le => self.f.code.op(pick(is_double, op::F64_LE, op::F32_LE)),
            BinaryOp::Gt => self.f.code.op(pick(is_double, op::F64_GT, op::F32_GT)),
            BinaryOp::Ge => self.f.code.op(pick(is_double, op::F64_GE, op::F32_GE)),
            BinaryOp::Min(_) | BinaryOp::Max(_) => {
                let y = self.temp(val);
                let x = self.temp(val);
                self.f.code.local_set(y);
                self.f.code.local_set(x);
                self.f.code.local_get(y);
                self.f.code.local_get(x);
                self.f.code.local_get(x);
                self.f.code.local_get(x);
                self.f.code.op(pick(is_double, op::F64_NE, op::F32_NE));
                if matches!(operator, BinaryOp::Min(_)) {
                    self.f.code.local_get(y);
                    self.f.code.local_get(x);
                } else {
                    self.f.code.local_get(x);
                    self.f.code.local_get(y);
                }
                self.f.code.op(pick(is_double, op::F64_LT, op::F32_LT));
                self.f.code.op(op::I32_OR);
                self.f.code.select();
            }
            BinaryOp::Rem(_) => {
                let y = self.temp(val);
                let x = self.temp(val);
                self.f.code.local_set(y);
                self.f.code.local_set(x);
                self.f.code.local_get(x);
                if !is_double {
                    self.f.code.op(op::F64_PROMOTE_F32);
                }
                self.f.code.local_get(y);
                if !is_double {
                    self.f.code.op(op::F64_PROMOTE_F32);
                }
                self.f.code.call(IMPORT_REMAINDER);
                if !is_double {
                    self.f.code.op(op::F32_DEMOTE_F64);
                }
            }
            _ => return no("a float operator that has no code yet"),
        }
        Ok(())
    }

    pub fn unary(&mut self, operator: UnaryOp, scalar: Scalar, source: Operand) -> Lower<()> {
        match scalar {
            Scalar::Bool => {
                self.push_class(source, Class::I32)?;
                match operator {
                    UnaryOp::Not => {
                        self.f.code.op(op::I32_EQZ);
                        Ok(())
                    }
                    _ => no("an operator on a bool"),
                }
            }
            Scalar::Int(int) => {
                if is_wide(scalar) {
                    return no("a 128-bit operator is read as a scalar");
                }
                self.int_unary(operator, int, source)
            }
            Scalar::Float(format) => self.float_unary(operator, format, source),
            _ => no("a unary operator on a pointer or a unit"),
        }
    }

    fn int_unary(&mut self, operator: UnaryOp, int: IntTy, source: Operand) -> Lower<()> {
        let width = int.width();
        let is_long = width == 64;
        let scalar = Scalar::Int(int);
        let class = scalar_class(scalar);
        let o = ops(is_long);
        match operator {
            UnaryOp::Neg => {
                self.constant(is_long, 0);
                self.push_class(source, class)?;
                self.f.code.op(o.sub);
                self.canonical(scalar);
            }
            UnaryOp::Not => {
                self.push_class(source, class)?;
                self.constant(is_long, -1);
                self.f.code.op(o.xor);
                self.canonical(scalar);
            }
            UnaryOp::Abs(mode) => {
                let val = long_or_short(is_long);
                let value = self.temp(val);
                self.push_class(source, class)?;
                self.f.code.local_set(value);
                self.constant(is_long, 0);
                self.f.code.local_get(value);
                self.f.code.op(o.sub);
                self.f.code.local_get(value);
                self.f.code.local_get(value);
                self.constant(is_long, 0);
                self.f.code.op(o.lt_s);
                self.f.code.select();
                if mode == Mode::Saturating && int.is_signed() {
                    let (least, most) = int_bounds(int);
                    let result = self.temp(val);
                    self.f.code.local_set(result);
                    self.constant(is_long, most);
                    self.f.code.local_get(result);
                    self.f.code.local_get(value);
                    self.constant(is_long, least);
                    self.f.code.op(o.eq);
                    self.f.code.select();
                }
                self.canonical(scalar);
            }
            UnaryOp::LeadingZeros => {
                self.push_class(source, class)?;
                self.unsigned_bits(scalar);
                self.f.code.op(o.clz);
                if width < 32 {
                    self.f.code.i32_const((32 - width) as i32);
                    self.f.code.op(op::I32_SUB);
                }
            }
            UnaryOp::TrailingZeros => {
                self.push_class(source, class)?;
                if width < 32 {
                    self.f.code.i32_const(1 << width);
                    self.f.code.op(op::I32_OR);
                }
                self.f.code.op(o.ctz);
            }
            UnaryOp::CountOnes => {
                self.push_class(source, class)?;
                self.unsigned_bits(scalar);
                self.f.code.op(o.popcnt);
            }
            UnaryOp::SwapBytes => {
                self.push_class(source, class)?;
                if width == 8 {
                    return Ok(());
                }
                if width == 16 {
                    let value = self.temp(ValType::I32);
                    self.f.code.i32_const(0xffff);
                    self.f.code.op(op::I32_AND);
                    self.f.code.local_set(value);
                    self.f.code.local_get(value);
                    self.f.code.i32_const(8);
                    self.f.code.op(op::I32_SHL);
                    self.f.code.local_get(value);
                    self.f.code.i32_const(8);
                    self.f.code.op(op::I32_SHR_U);
                    self.f.code.op(op::I32_OR);
                    self.f.code.i32_const(0xffff);
                    self.f.code.op(op::I32_AND);
                    self.canonical(scalar);
                } else if width == 32 {
                    self.swap_word();
                } else {
                    let value = self.temp(ValType::I64);
                    self.f.code.local_set(value);
                    self.swap_long(value);
                }
            }
            UnaryOp::ReverseBits => {
                self.push_class(source, class)?;
                let value = self.temp(ValType::I64);
                if !is_long {
                    self.f.code.op(op::I64_EXTEND_I32_U);
                }
                self.f.code.local_set(value);
                self.reverse_long(value);
                if !is_long {
                    self.f.code.i64_const((64 - width) as i64);
                    self.f.code.op(op::I64_SHR_U);
                    self.f.code.op(op::I32_WRAP_I64);
                    self.canonical(scalar);
                }
            }
            _ => return no("an integer operator that has no code yet"),
        }
        Ok(())
    }

    pub fn swap_long(&mut self, value: u32) {
        self.f.code.local_get(value);
        self.f.code.op(op::I32_WRAP_I64);
        self.swap_word();
        self.f.code.op(op::I64_EXTEND_I32_U);
        self.f.code.i64_const(32);
        self.f.code.op(op::I64_SHL);
        self.f.code.local_get(value);
        self.f.code.i64_const(32);
        self.f.code.op(op::I64_SHR_U);
        self.f.code.op(op::I32_WRAP_I64);
        self.swap_word();
        self.f.code.op(op::I64_EXTEND_I32_U);
        self.f.code.op(op::I64_OR);
    }

    pub fn reverse_long(&mut self, value: u32) {
        self.reverse_step(value, 1, 0x5555_5555_5555_5555);
        self.reverse_step(value, 2, 0x3333_3333_3333_3333);
        self.reverse_step(value, 4, 0x0f0f_0f0f_0f0f_0f0f);
        self.reverse_step(value, 8, 0x00ff_00ff_00ff_00ff);
        self.reverse_step(value, 16, 0x0000_ffff_0000_ffff);
        self.f.code.local_get(value);
        self.f.code.i64_const(32);
        self.f.code.op(op::I64_ROTL);
    }

    fn reverse_step(&mut self, value: u32, shift: i64, mask: i64) {
        self.f.code.local_get(value);
        self.f.code.i64_const(shift);
        self.f.code.op(op::I64_SHR_U);
        self.f.code.i64_const(mask);
        self.f.code.op(op::I64_AND);
        self.f.code.local_get(value);
        self.f.code.i64_const(mask);
        self.f.code.op(op::I64_AND);
        self.f.code.i64_const(shift);
        self.f.code.op(op::I64_SHL);
        self.f.code.op(op::I64_OR);
        self.f.code.local_set(value);
    }

    fn swap_word(&mut self) {
        let value = self.temp(ValType::I32);
        self.f.code.local_set(value);
        self.f.code.local_get(value);
        self.f.code.i32_const(0x00ff_00ff);
        self.f.code.op(op::I32_AND);
        self.f.code.i32_const(8);
        self.f.code.op(op::I32_ROTR);
        self.f.code.local_get(value);
        self.f.code.i32_const(0xff00_ff00u32 as i32);
        self.f.code.op(op::I32_AND);
        self.f.code.i32_const(8);
        self.f.code.op(op::I32_ROTL);
        self.f.code.op(op::I32_OR);
    }

    fn float_unary(&mut self, operator: UnaryOp, format: Format, source: Operand) -> Lower<()> {
        let is_double = matches!(format, Format::Binary64);
        let class = if is_double { Class::F64 } else { Class::F32 };
        let val = if is_double { ValType::F64 } else { ValType::F32 };
        self.push_class(source, class)?;
        match operator {
            UnaryOp::Neg => self.f.code.op(pick(is_double, op::F64_NEG, op::F32_NEG)),
            UnaryOp::Abs(_) => self.f.code.op(pick(is_double, op::F64_ABS, op::F32_ABS)),
            UnaryOp::Sqrt(_) => self.f.code.op(pick(is_double, op::F64_SQRT, op::F32_SQRT)),
            UnaryOp::IsNan => {
                let value = self.temp(val);
                self.f.code.local_tee(value);
                self.f.code.local_get(value);
                self.f.code.op(pick(is_double, op::F64_NE, op::F32_NE));
            }
            UnaryOp::Canonical => {
                let value = self.temp(val);
                self.f.code.local_set(value);
                if is_double {
                    self.f.code.f64_const_bits(0x7ff8_0000_0000_0000);
                } else {
                    self.f.code.f32_const_bits(0x7fc0_0000);
                }
                self.f.code.local_get(value);
                self.f.code.local_get(value);
                self.f.code.local_get(value);
                self.f.code.op(pick(is_double, op::F64_NE, op::F32_NE));
                self.f.code.select();
            }
            UnaryOp::ToWhole(_, way) => match way {
                Rounding::TowardZero => self.f.code.op(pick(is_double, op::F64_TRUNC, op::F32_TRUNC)),
                Rounding::TowardNegative => self.f.code.op(pick(is_double, op::F64_FLOOR, op::F32_FLOOR)),
                Rounding::TowardPositive => self.f.code.op(pick(is_double, op::F64_CEIL, op::F32_CEIL)),
                Rounding::TiesEven => self.f.code.op(pick(is_double, op::F64_NEAREST, op::F32_NEAREST)),
                Rounding::TiesAway => {
                    let value = self.temp(ValType::F64);
                    if !is_double {
                        self.f.code.op(op::F64_PROMOTE_F32);
                    }
                    self.f.code.local_set(value);
                    self.f.code.local_get(value);
                    if is_double {
                        self.f.code.f64_const_bits(0x3fdf_ffff_ffff_ffff);
                    } else {
                        self.f.code.f64_const_bits(0x3fe0_0000_0000_0000);
                    }
                    self.f.code.local_get(value);
                    self.f.code.op(op::F64_COPYSIGN);
                    self.f.code.op(op::F64_ADD);
                    self.f.code.op(op::F64_TRUNC);
                    self.f.code.local_get(value);
                    self.f.code.op(op::F64_COPYSIGN);
                    if !is_double {
                        self.f.code.op(op::F32_DEMOTE_F64);
                    }
                }
            },
            _ => return no("a float operator that has no code yet"),
        }
        Ok(())
    }

}
