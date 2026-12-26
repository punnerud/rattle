// Modified for Rattle MPE: addresses of lanes are checked in 64 bits. See README.md.
use crate::classes::{Class, Scalar, scalar_class};
use crate::compiler::{Addr, Compiler, Lower, Slot, no};
use crate::wasm::code::{ValType, op};
use layout::{Concrete, View};
use mir::{Intrinsic, Local, Mask, Operand, Rvalue, Ty, VectorOp};

#[derive(Clone, Copy)]
pub struct Lanes {
    pub ty: Concrete,
    pub scalar: Scalar,
    pub class: Class,
    pub size: u32,
    pub count: u32,
}

fn works_on_lanes(name: &Intrinsic<'_>) -> bool {
    match name {
        Intrinsic::Offset | Intrinsic::Addr | Intrinsic::WithAddr => true,
        Intrinsic::ExposeProvenance | Intrinsic::WithExposedProvenance => true,
        Intrinsic::FunnelShl | Intrinsic::FunnelShr => true,
        _ => false,
    }
}

fn lane_operands(rvalue: &Rvalue<'_>) -> Lower<Vec<Operand>> {
    let mut found: Vec<Operand> = Vec::new();
    match rvalue {
        Rvalue::Operand(a) => found.push(*a),
        Rvalue::Unary(_, _, a) => found.push(*a),
        Rvalue::Binary(_, _, a, b) => {
            found.push(*a);
            found.push(*b);
        }
        Rvalue::MulAdd(_, _, a, b, c) => {
            found.push(*a);
            found.push(*b);
            found.push(*c);
        }
        Rvalue::Cast(_, _, a) => found.push(*a),
        Rvalue::TruncatingCast(_, _, a) => found.push(*a),
        Rvalue::SaturatingCast(_, _, a) => found.push(*a),
        Rvalue::BitCast(_, _, a) => found.push(*a),
        Rvalue::RoundingCast(_, _, _, a) => found.push(*a),
        Rvalue::ChooseBits(_, a) => found.push(*a),
        Rvalue::Intrinsic(name, operands) => {
            if !works_on_lanes(name) {
                return no("an intrinsic that does not work on lanes");
            }
            for operand in operands.clone() {
                found.push(operand);
            }
        }
        _ => return no("an operation that does not work on lanes"),
    }
    Ok(found)
}

impl<'p> Compiler<'p> {
    pub fn lanes_of(&mut self, ty: Concrete) -> Lower<Option<Lanes>> {
        let (lane, count) = match self.types.view(ty) {
            View::Simd(lane, count) => (lane, count),
            _ => return Ok(None),
        };
        if count > 64 {
            return no("a vector of more than 64 lanes");
        }
        let scalar = self.scalar(lane)?;
        let info = self.info(lane)?;
        Ok(Some(Lanes {
            ty: lane,
            scalar,
            class: scalar_class(scalar),
            size: info.size as u32,
            count: count as u32,
        }))
    }

    fn vector_lanes(&mut self, ty: Concrete) -> Lower<Lanes> {
        match self.lanes_of(ty)? {
            Some(lanes) => Ok(lanes),
            None => no("a vector operation on a value that is not a vector"),
        }
    }

    fn operand_lanes(&mut self, operand: Operand) -> Lower<Lanes> {
        let ty = self.operand_type(operand)?;
        self.vector_lanes(ty)
    }

    fn lane_value(&self, lanes: Lanes) -> Lower<ValType> {
        match lanes.class.val_type() {
            Some(val) => Ok(val),
            None => no("a vector of 128-bit lanes"),
        }
    }

    fn lane_scalar(&mut self, operand: Operand) -> Lower<Scalar> {
        let ty = self.operand_type(operand)?;
        match self.lanes_of(ty)? {
            Some(lanes) => Ok(lanes.scalar),
            None => self.scalar(ty),
        }
    }

    fn push_lane(&mut self, operand: Operand, lane: u32) -> Lower<Class> {
        let ty = self.operand_type(operand)?;
        match self.lanes_of(ty)? {
            Some(lanes) => {
                self.lane_value(lanes)?;
                let from = self.address(operand)?;
                let at = self.offset(from, lane * lanes.size);
                self.load(at, lanes.scalar)?;
                Ok(lanes.class)
            }
            None => self.push(operand),
        }
    }

    fn push_lane_class(&mut self, operand: Operand, lane: u32, expected: Class) -> Lower<()> {
        let found = self.push_lane(operand, lane)?;
        if found != expected {
            return no("a lane has another class than its vector");
        }
        Ok(())
    }

    fn push_top_bit(&mut self, scalar: Scalar) -> Lower<()> {
        match scalar {
            Scalar::Bool => Ok(()),
            Scalar::Int(int) => {
                if int.width() == 64 {
                    self.f.code.i64_const(63);
                    self.f.code.op(op::I64_SHR_U);
                    self.f.code.op(op::I32_WRAP_I64);
                } else if int.width() <= 32 {
                    self.f.code.i32_const((int.width() - 1) as i32);
                    self.f.code.op(op::I32_SHR_U);
                    self.f.code.i32_const(1);
                    self.f.code.op(op::I32_AND);
                } else {
                    return no("a vector of 128-bit lanes");
                }
                Ok(())
            }
            _ => no("a mask of lanes that are not integers"),
        }
    }

    fn push_active(&mut self, mask: Mask, lane: u32) -> Lower<()> {
        match mask {
            Mask::TrueLanes(source) => self.push_lane_class(source, lane, Class::I32),
            Mask::TopBits(source) => {
                let scalar = self.lane_scalar(source)?;
                self.push_lane(source, lane)?;
                self.push_top_bit(scalar)
            }
            Mask::SetBits(source) => {
                self.push_wide(source)?;
                self.f.code.i64_const(lane as i64);
                self.f.code.op(op::I64_SHR_U);
                self.f.code.op(op::I32_WRAP_I64);
                self.f.code.i32_const(1);
                self.f.code.op(op::I32_AND);
                Ok(())
            }
            Mask::FirstLanes(source) => {
                self.f.code.i64_const(lane as i64);
                self.push_wide(source)?;
                self.f.code.op(op::I64_LT_U);
                Ok(())
            }
        }
    }

    fn vector_target(&mut self, target: Local) -> Lower<(Addr, Lanes)> {
        let slot = self.slot(target)?;
        let lanes = self.vector_lanes(slot.ty)?;
        if slot.class != Class::Memory {
            return no("a vector is assigned to a scalar");
        }
        Ok((Addr::Frame(slot.index), lanes))
    }

    fn store_lane(&mut self, to: Addr, lanes: Lanes, lane: u32, value: u32) -> Lower<()> {
        let store = self.store_op(lanes.scalar)?;
        let at = self.offset(to, lane * lanes.size);
        let offset = self.push_base(at);
        self.f.code.local_get(value);
        self.f.code.memory(store, offset);
        Ok(())
    }

    fn push_index(&mut self, operand: Operand, lane: u32) -> Lower<()> {
        let scalar = self.lane_scalar(operand)?;
        let class = self.push_lane(operand, lane)?;
        match class {
            Class::I32 => {
                self.unsigned_bits(scalar);
                Ok(())
            }
            Class::I64 => {
                self.f.code.op(op::I32_WRAP_I64);
                Ok(())
            }
            _ => no("an index that is not an integer"),
        }
    }

    fn lane_at(&mut self, base: Addr, size: u32) -> Addr {
        let at = self.temp(ValType::I32);
        self.f.code.local_set(at);
        self.push_address(base);
        self.f.code.op(op::I64_EXTEND_I32_U);
        self.f.code.local_get(at);
        self.f.code.op(op::I64_EXTEND_I32_U);
        self.f.code.i64_const(size as i64);
        self.f.code.op(op::I64_MUL);
        self.f.code.op(op::I64_ADD);
        self.narrow();
        self.f.code.local_set(at);
        Addr::Local(at, 0)
    }

    pub fn vector(&mut self, target: Local, operation: &VectorOp<'_>) -> Lower<()> {
        match operation {
            VectorOp::EachLane(rvalue) => self.each_lane(target, rvalue, false),
            VectorOp::AllOnesIf(test) => self.each_lane(target, test, true),
            VectorOp::LaneIndices => {
                let (to, lanes) = self.vector_target(target)?;
                let val = self.lane_value(lanes)?;
                let value = self.temp(val);
                let mut lane = 0;
                while lane < lanes.count {
                    match lanes.class {
                        Class::I64 => self.f.code.i64_const(lane as i64),
                        Class::I32 => self.f.code.i32_const(lane as i32),
                        _ => return no("lane indices that are not integers"),
                    }
                    self.f.code.local_set(value);
                    self.store_lane(to, lanes, lane, value)?;
                    lane += 1;
                }
                Ok(())
            }
            VectorOp::Select(mask, on_true, on_false) => {
                let (to, lanes) = self.vector_target(target)?;
                let val = self.lane_value(lanes)?;
                let value = self.temp(val);
                let mut lane = 0;
                while lane < lanes.count {
                    self.push_lane_class(*on_true, lane, lanes.class)?;
                    self.push_lane_class(*on_false, lane, lanes.class)?;
                    self.push_active(*mask, lane)?;
                    self.f.code.select();
                    self.f.code.local_set(value);
                    self.store_lane(to, lanes, lane, value)?;
                    lane += 1;
                }
                Ok(())
            }
            VectorOp::Fold(operator, start, source) => {
                let lanes = self.operand_lanes(*source)?;
                let val = self.lane_value(lanes)?;
                let start_ty = self.operand_type(*start)?;
                let scalar = self.scalar(start_ty)?;
                let total_val = match scalar_class(scalar).val_type() {
                    Some(val) => val,
                    None => return no("a fold of 128-bit values"),
                };
                let mark = self.f.locals.len();
                let total = self.temp(total_val);
                let each = self.temp(val);
                self.f.locals.push(Slot {
                    ty: start_ty,
                    class: scalar_class(scalar),
                    size: 0,
                    index: total,
                    parts: 0,
                    borrowed: false,
                });
                self.f.locals.push(Slot {
                    ty: lanes.ty,
                    class: lanes.class,
                    size: lanes.size as u64,
                    index: each,
                    parts: 0,
                    borrowed: false,
                });
                self.push(*start)?;
                self.f.code.local_set(total);
                let mut outcome: Lower<()> = Ok(());
                let mut lane = 0;
                while lane < lanes.count {
                    outcome = self.fold_step(*operator, scalar, *source, lane, mark as u32, total, each);
                    if outcome.is_err() {
                        break;
                    }
                    lane += 1;
                }
                self.f.locals.truncate(mark);
                outcome?;
                self.f.code.local_get(total);
                self.finish(target, scalar_class(scalar))
            }
            VectorOp::GetLane(source, position) => {
                let lanes = self.operand_lanes(*source)?;
                self.lane_value(lanes)?;
                let from = self.address(*source)?;
                self.push_index(*position, 0)?;
                let at = self.lane_at(from, lanes.size);
                self.load(at, lanes.scalar)?;
                self.finish(target, lanes.class)
            }
            VectorOp::SetLane(source, position, new) => {
                let (to, lanes) = self.vector_target(target)?;
                let store = self.store_op(lanes.scalar)?;
                self.move_operand(to, *source)?;
                self.push_index(*position, 0)?;
                let at = self.lane_at(to, lanes.size);
                let offset = self.push_base(at);
                self.push_class(*new, lanes.class)?;
                self.f.code.memory(store, offset);
                Ok(())
            }
            VectorOp::Shuffle(first, second, indices) => {
                let (to, lanes) = self.vector_target(target)?;
                let first_lanes = self.operand_lanes(*first)?;
                let second_lanes = self.operand_lanes(*second)?;
                let first_at = self.address(*first)?;
                let second_at = self.address(*second)?;
                let total = lanes.count * lanes.size;
                let buffer = Addr::Frame(self.frame_alloc(total as u64, 16)?);
                let mut lane = 0;
                for index in indices.clone() {
                    if lane >= lanes.count {
                        return no("a shuffle with more indices than lanes");
                    }
                    let from = if index < first_lanes.count {
                        self.offset(first_at, index * lanes.size)
                    } else if index - first_lanes.count < second_lanes.count {
                        self.offset(second_at, (index - first_lanes.count) * lanes.size)
                    } else {
                        return no("a shuffle index past both vectors");
                    };
                    let at = self.offset(buffer, lane * lanes.size);
                    self.copy(at, from, lanes.size as u64);
                    lane += 1;
                }
                if lane != lanes.count {
                    return no("a shuffle with fewer indices than lanes");
                }
                self.copy(to, buffer, total as u64);
                Ok(())
            }
            VectorOp::ShuffleBy(first, second, indices) => {
                let (to, lanes) = self.vector_target(target)?;
                let first_lanes = self.operand_lanes(*first)?;
                let second_lanes = self.operand_lanes(*second)?;
                let first_at = self.address(*first)?;
                let second_at = self.address(*second)?;
                let first_bytes = first_lanes.count * lanes.size;
                let second_bytes = second_lanes.count * lanes.size;
                let total = lanes.count * lanes.size;
                let both = Addr::Frame(self.frame_alloc((first_bytes + second_bytes) as u64, 16)?);
                let buffer = Addr::Frame(self.frame_alloc(total as u64, 16)?);
                self.copy(both, first_at, first_bytes as u64);
                let after = self.offset(both, first_bytes);
                self.copy(after, second_at, second_bytes as u64);
                let mut lane = 0;
                while lane < lanes.count {
                    let mark = self.temps_mark();
                    self.push_index(*indices, lane)?;
                    let from = self.lane_at(both, lanes.size);
                    let at = self.offset(buffer, lane * lanes.size);
                    self.copy(at, from, lanes.size as u64);
                    self.temps_release(mark);
                    lane += 1;
                }
                self.copy(to, buffer, total as u64);
                Ok(())
            }
            VectorOp::Swizzle(block, table, indices) => {
                let (to, lanes) = self.vector_target(target)?;
                let val = self.lane_value(lanes)?;
                let table_lanes = self.operand_lanes(*table)?;
                let table_at = self.address(*table)?;
                let total = lanes.count * lanes.size;
                let buffer = Addr::Frame(self.frame_alloc(total as u64, 16)?);
                let index = self.temp(ValType::I32);
                let value = self.temp(val);
                let mut lane = 0;
                while lane < lanes.count {
                    let (start, limit) = match block {
                        Some(size) => {
                            if *size == 0 {
                                return no("a swizzle with empty blocks");
                            }
                            (lane - lane % *size, *size)
                        }
                        None => (0, table_lanes.count),
                    };
                    let mark = self.temps_mark();
                    self.push_index(*indices, lane)?;
                    self.f.code.local_set(index);
                    match lanes.class {
                        Class::I64 => self.f.code.i64_const(0),
                        Class::I32 => self.f.code.i32_const(0),
                        _ => return no("a swizzle of lanes that are not integers"),
                    }
                    self.f.code.local_set(value);
                    self.f.code.local_get(index);
                    self.f.code.i32_const(limit as i32);
                    self.f.code.op(op::I32_LT_U);
                    self.f.code.if_();
                    self.f.code.local_get(index);
                    let block_at = self.offset(table_at, start * lanes.size);
                    let from = self.lane_at(block_at, lanes.size);
                    self.load(from, lanes.scalar)?;
                    self.f.code.local_set(value);
                    self.f.code.end();
                    self.store_lane(buffer, lanes, lane, value)?;
                    self.temps_release(mark);
                    lane += 1;
                }
                self.copy(to, buffer, total as u64);
                Ok(())
            }
            VectorOp::ToBools(mask) => {
                let (to, lanes) = self.vector_target(target)?;
                let value = self.temp(ValType::I32);
                let mut lane = 0;
                while lane < lanes.count {
                    self.push_active(*mask, lane)?;
                    self.f.code.local_set(value);
                    self.store_lane(to, lanes, lane, value)?;
                    lane += 1;
                }
                Ok(())
            }
            VectorOp::ToBitmask(mask) => {
                let lanes = self.operand_lanes(*mask)?;
                self.f.code.i64_const(0);
                let mut lane = 0;
                while lane < lanes.count {
                    self.push_lane(*mask, lane)?;
                    self.push_top_bit(lanes.scalar)?;
                    self.f.code.op(op::I64_EXTEND_I32_U);
                    self.f.code.i64_const(lane as i64);
                    self.f.code.op(op::I64_SHL);
                    self.f.code.op(op::I64_OR);
                    lane += 1;
                }
                self.finish(target, Class::I64)
            }
            VectorOp::FromArray(source) => self.copy_whole(target, *source),
            VectorOp::ToArray(source) => self.copy_whole(target, *source),
            VectorOp::Reinterpret(source) => self.copy_whole(target, *source),
            VectorOp::MaskedLoad(mask, pointer, fallback) => {
                let (to, lanes) = self.vector_target(target)?;
                let val = self.lane_value(lanes)?;
                let value = self.temp(val);
                let from = self.pointer_addr(*pointer)?;
                let mut lane = 0;
                while lane < lanes.count {
                    self.push_active(*mask, lane)?;
                    self.f.code.if_with(val);
                    let at = self.offset(from, lane * lanes.size);
                    self.load(at, lanes.scalar)?;
                    self.f.code.else_();
                    self.push_lane_class(*fallback, lane, lanes.class)?;
                    self.f.code.end();
                    self.f.code.local_set(value);
                    self.store_lane(to, lanes, lane, value)?;
                    lane += 1;
                }
                Ok(())
            }
            VectorOp::Gather(mask, pointers, fallback) => {
                let (to, lanes) = self.vector_target(target)?;
                let val = self.lane_value(lanes)?;
                let value = self.temp(val);
                let from = self.temp(ValType::I32);
                let mut lane = 0;
                while lane < lanes.count {
                    self.push_active(*mask, lane)?;
                    self.f.code.if_with(val);
                    self.push_lane_class(*pointers, lane, Class::I64)?;
                    self.narrow();
                    self.f.code.local_set(from);
                    self.load(Addr::Local(from, 0), lanes.scalar)?;
                    self.f.code.else_();
                    self.push_lane_class(*fallback, lane, lanes.class)?;
                    self.f.code.end();
                    self.f.code.local_set(value);
                    self.store_lane(to, lanes, lane, value)?;
                    lane += 1;
                }
                Ok(())
            }
            VectorOp::MaskedStore(mask, pointer, source) => {
                let lanes = self.operand_lanes(*source)?;
                let from = self.address(*source)?;
                let to = self.pointer_addr(*pointer)?;
                let mut lane = 0;
                while lane < lanes.count {
                    self.push_active(*mask, lane)?;
                    self.f.code.if_();
                    let at = self.offset(to, lane * lanes.size);
                    let lane_from = self.offset(from, lane * lanes.size);
                    self.copy(at, lane_from, lanes.size as u64);
                    self.f.code.end();
                    lane += 1;
                }
                Ok(())
            }
            VectorOp::Scatter(mask, pointers, source) => {
                let lanes = self.operand_lanes(*source)?;
                let from = self.address(*source)?;
                let to = self.temp(ValType::I32);
                let mut lane = 0;
                while lane < lanes.count {
                    self.push_active(*mask, lane)?;
                    self.f.code.if_();
                    self.push_lane_class(*pointers, lane, Class::I64)?;
                    self.narrow();
                    self.f.code.local_set(to);
                    let lane_from = self.offset(from, lane * lanes.size);
                    self.copy(Addr::Local(to, 0), lane_from, lanes.size as u64);
                    self.f.code.end();
                    lane += 1;
                }
                Ok(())
            }
            VectorOp::Sha256Rounds(_, _) => no("SHA-256 rounds on vectors"),
            VectorOp::Sha256Schedule(_) => no("a SHA-256 schedule on vectors"),
        }
    }

    fn fold_step(
        &mut self,
        operator: mir::BinaryOp,
        scalar: Scalar,
        source: Operand,
        lane: u32,
        hidden: u32,
        total: u32,
        each: u32,
    ) -> Lower<()> {
        self.push_lane(source, lane)?;
        self.f.code.local_set(each);
        self.binary(operator, scalar, Operand::Copy(hidden), Operand::Copy(hidden + 1))?;
        self.f.code.local_set(total);
        Ok(())
    }

    fn copy_whole(&mut self, target: Local, source: Operand) -> Lower<()> {
        let slot = self.slot(target)?;
        if slot.class == Class::Zero {
            return Ok(());
        }
        if slot.class != Class::Memory {
            return no("a vector is assigned to a scalar");
        }
        let ty = self.operand_type(source)?;
        let info = self.info(ty)?;
        if info.class != Class::Memory {
            return no("a scalar is read as a vector");
        }
        let from = self.address(source)?;
        let size = if info.size < slot.size { info.size } else { slot.size };
        self.copy(Addr::Frame(slot.index), from, size);
        Ok(())
    }

    fn each_lane(&mut self, target: Local, rvalue: &Rvalue<'_>, all_ones: bool) -> Lower<()> {
        let (to, lanes) = self.vector_target(target)?;
        let target_slot = self.slot(target)?;
        let operands = lane_operands(rvalue)?;
        let mut sources: Vec<(Local, Slot, Lanes, u32)> = Vec::new();
        let mut position = 0;
        while position < operands.len() {
            let operand = operands[position];
            position += 1;
            let ty = self.operand_type(operand)?;
            let found = match self.lanes_of(ty)? {
                Some(found) => found,
                None => continue,
            };
            let local = match operand {
                Operand::Copy(local) => local,
                _ => return no("a constant vector as an operand"),
            };
            let mut is_known = false;
            let mut seen = 0;
            while seen < sources.len() {
                if sources[seen].0 == local {
                    is_known = true;
                }
                seen += 1;
            }
            if is_known {
                continue;
            }
            let slot = self.slot(local)?;
            if slot.class != Class::Memory {
                return no("a vector that is not in memory");
            }
            let temp = match found.class.val_type() {
                Some(val) => self.temp(val),
                None => 0,
            };
            sources.push((local, slot, found, temp));
        }

        let result_ty = if all_ones { self.resolve(Ty::Bool)? } else { lanes.ty };
        let result_class = if all_ones { Class::I32 } else { lanes.class };
        let result_temp = match result_class.val_type() {
            Some(val) => self.temp(val),
            None => 0,
        };
        if all_ones && lanes.class != Class::I32 && lanes.class != Class::I64 {
            return no("a mask of lanes that are not integers");
        }
        let hidden = self.f.locals.len() as u32;
        self.f.locals.push(Slot {
            ty: result_ty,
            class: result_class,
            size: if all_ones { 1 } else { lanes.size as u64 },
            index: result_temp,
            parts: 0,
                    borrowed: false,
        });

        let mut outcome: Lower<()> = Ok(());
        let mut lane = 0;
        while lane < lanes.count {
            let mark = self.temps_mark();
            if result_class == Class::Memory {
                self.f.locals[hidden as usize].index = target_slot.index + lane * lanes.size;
            }
            let mut index = 0;
            while index < sources.len() {
                let (local, slot, found, temp) = sources[index];
                index += 1;
                let offset = slot.index + lane * found.size;
                if found.class == Class::Memory {
                    self.f.locals[local as usize] = Slot {
                        ty: found.ty,
                        class: Class::Memory,
                        size: found.size as u64,
                        index: offset,
                        parts: 0,
                    borrowed: false,
                    };
                    continue;
                }
                match self.load(Addr::Frame(offset), found.scalar) {
                    Ok(()) => {}
                    Err(reason) => {
                        outcome = Err(reason);
                        break;
                    }
                }
                self.f.code.local_set(temp);
                self.f.locals[local as usize] = Slot {
                    ty: found.ty,
                    class: found.class,
                    size: found.size as u64,
                    index: temp,
                    parts: 0,
                    borrowed: false,
                };
            }
            if outcome.is_ok() {
                outcome = self.assign(hidden, rvalue);
            }
            index = 0;
            while index < sources.len() {
                self.f.locals[sources[index].0 as usize] = sources[index].1;
                index += 1;
            }
            if outcome.is_err() {
                break;
            }
            if all_ones {
                match lanes.class {
                    Class::I64 => {
                        self.f.code.i64_const(0);
                        self.f.code.local_get(result_temp);
                        self.f.code.op(op::I64_EXTEND_I32_U);
                        self.f.code.op(op::I64_SUB);
                        let wide = self.temp(ValType::I64);
                        self.f.code.local_set(wide);
                        outcome = self.store_lane(to, lanes, lane, wide);
                    }
                    _ => {
                        self.f.code.i32_const(0);
                        self.f.code.local_get(result_temp);
                        self.f.code.op(op::I32_SUB);
                        self.f.code.local_set(result_temp);
                        outcome = self.store_lane(to, lanes, lane, result_temp);
                    }
                }
            } else if result_class != Class::Memory {
                outcome = self.store_lane(to, lanes, lane, result_temp);
            }
            self.temps_release(mark);
            if outcome.is_err() {
                break;
            }
            lane += 1;
        }
        self.f.locals.truncate(hidden as usize);
        outcome
    }
}
