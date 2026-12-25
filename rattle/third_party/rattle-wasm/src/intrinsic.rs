use crate::classes::{Class, Scalar, is_signed, is_wide, scalar_class};
use crate::compiler::{Addr, Compiler, Lower, Slot, no};
use crate::wasm::code::{ValType, op};
use layout::{Concrete, View};
use mir::{BinaryOp, IntTy, Intrinsic, List, Local, Operand, Ty, WideOp};

impl<'p> Compiler<'p> {
    pub fn intrinsic(
        &mut self,
        target: Local,
        slot: Slot,
        name: &Intrinsic<'_>,
        operands: &List<'_, Operand>,
    ) -> Lower<()> {
        let mut sources: Vec<Operand> = Vec::new();
        for operand in operands.clone() {
            sources.push(operand);
        }
        let count = sources.len();
        match name {
            Intrinsic::Wide(operation, pair) => {
                if count < 2 {
                    return no("a wide operation without two operands");
                }
                let pair = self.resolve(*pair)?;
                self.info(pair)?;
                let to = match slot.class {
                    Class::Memory => Addr::Frame(slot.index),
                    _ => return no("a wide operation into a scalar"),
                };
                self.f.pair_parts = self.parts(slot);
                self.f.pair_stored = 0;
                let outcome = self.wide_op(*operation, pair, &sources, to);
                if self.f.pair_parts.is_some() && self.f.pair_stored == 2 {
                    self.f.direct = true;
                }
                self.f.pair_parts = None;
                outcome
            }
            Intrinsic::FunnelShl | Intrinsic::FunnelShr => {
                if count != 3 {
                    return no("a funnel shift without three operands");
                }
                let is_left = matches!(name, Intrinsic::FunnelShl);
                self.funnel(is_left, &sources)?;
                let class = self.operand_class(sources[0])?;
                self.finish(target, class)
            }
            Intrinsic::Select(_) => {
                if count != 3 {
                    return no("a select without three operands");
                }
                match slot.class {
                    Class::Zero => Ok(()),
                    Class::Memory => {
                        let to = Addr::Frame(slot.index);
                        self.push_class(sources[0], Class::I32)?;
                        self.f.code.if_();
                        self.move_operand(to, sources[1])?;
                        self.f.code.else_();
                        self.move_operand(to, sources[2])?;
                        self.f.code.end();
                        Ok(())
                    }
                    _ => {
                        self.push_class(sources[1], slot.class)?;
                        self.push_class(sources[2], slot.class)?;
                        self.push_class(sources[0], Class::I32)?;
                        self.f.code.select();
                        self.finish(target, slot.class)
                    }
                }
            }
            Intrinsic::BlackBox(_) => {
                if count != 1 {
                    return no("a black box without one operand");
                }
                self.assign_operand(slot, target, sources[0])
            }
            Intrinsic::Repeat(ty) => {
                if count != 1 {
                    return no("a repeat without one operand");
                }
                let array = self.resolve(*ty)?;
                self.repeat(array, sources[0], slot)
            }
            Intrinsic::Transmute(from, to) => {
                if count != 1 {
                    return no("a transmute without one operand");
                }
                let origin = self.resolve(*from)?;
                let goal = self.resolve(*to)?;
                self.transmute(origin, goal, sources[0], slot, target)
            }
            Intrinsic::Prefetch | Intrinsic::SpinLoop | Intrinsic::Fence => Ok(()),
            Intrinsic::Wake => {
                if !self.carried.threaded {
                    return Ok(());
                }
                if count != 1 && count != 2 {
                    return no("a wake without one or two operands");
                }
                self.push_pointer(sources[0])?;
                if count == 2 {
                    self.push_class(sources[1], Class::I32)?;
                } else {
                    self.f.code.i32_const(-1);
                }
                self.f.code.atomic(op::FE_NOTIFY, 2);
                self.f.code.drop_();
                Ok(())
            }
            Intrinsic::Offset => {
                if count != 2 {
                    return no("an offset without two operands");
                }
                self.push_class(sources[0], Class::I64)?;
                self.push_class(sources[1], Class::I64)?;
                self.f.code.op(op::I64_ADD);
                self.finish(target, Class::I64)
            }
            Intrinsic::Distance => {
                if count != 2 {
                    return no("a distance without two operands");
                }
                self.push_class(sources[0], Class::I64)?;
                self.push_class(sources[1], Class::I64)?;
                self.f.code.op(op::I64_SUB);
                self.finish(target, Class::I64)
            }
            Intrinsic::Addr | Intrinsic::ExposeProvenance | Intrinsic::WithExposedProvenance => {
                if count != 1 {
                    return no("an address without one operand");
                }
                self.push_class(sources[0], Class::I64)?;
                self.finish(target, Class::I64)
            }
            Intrinsic::WithAddr => {
                if count != 2 {
                    return no("a new address without two operands");
                }
                self.push_class(sources[1], Class::I64)?;
                self.finish(target, Class::I64)
            }
            Intrinsic::MapPages => {
                if count != 1 {
                    return no("a mapping without one operand");
                }
                self.push_class(sources[0], Class::I64)?;
                self.call_slot(self.runtime.map_pages);
                self.finish(target, Class::I64)
            }
            Intrinsic::UnmapPages => {
                if count != 2 {
                    return no("an unmapping without two operands");
                }
                self.push_class(sources[0], Class::I64)?;
                self.push_class(sources[1], Class::I64)?;
                self.call_slot(self.runtime.unmap_pages);
                Ok(())
            }
            Intrinsic::RemapPages => {
                if count != 3 {
                    return no("a remapping without three operands");
                }
                self.push_class(sources[0], Class::I64)?;
                self.push_class(sources[1], Class::I64)?;
                self.push_class(sources[2], Class::I64)?;
                self.call_slot(self.runtime.remap_pages);
                self.finish(target, Class::I64)
            }
            Intrinsic::AtomicLoad(_, ty) => {
                if count != 1 {
                    return no("an atomic load without one operand");
                }
                let scalar = self.atomic_scalar(*ty)?;
                if self.carried.threaded {
                    self.push_pointer(sources[0])?;
                    self.atomic(op::FE_LOAD, scalar);
                    self.canonical(scalar);
                    return self.finish(target, scalar_class(scalar));
                }
                let from = self.pointer_addr(sources[0])?;
                self.load(from, scalar)?;
                self.finish(target, scalar_class(scalar))
            }
            Intrinsic::AtomicStore(_, ty) => {
                if count != 2 {
                    return no("an atomic store without two operands");
                }
                let scalar = self.atomic_scalar(*ty)?;
                let store = self.store_op(scalar)?;
                self.push_pointer(sources[0])?;
                self.push_class(sources[1], scalar_class(scalar))?;
                if self.carried.threaded {
                    self.atomic(op::FE_STORE, scalar);
                } else {
                    self.f.code.memory(store, 0);
                }
                Ok(())
            }
            Intrinsic::Swap(_, ty) => {
                if count != 2 {
                    return no("an atomic swap without two operands");
                }
                let scalar = self.atomic_scalar(*ty)?;
                if self.carried.threaded {
                    self.push_pointer(sources[0])?;
                    self.push_class(sources[1], scalar_class(scalar))?;
                    self.atomic(op::FE_EXCHANGE, scalar);
                    self.canonical(scalar);
                    return self.finish(target, scalar_class(scalar));
                }
                let store = self.store_op(scalar)?;
                let at = self.pointer_addr(sources[0])?;
                self.load(at, scalar)?;
                let offset = self.push_base(at);
                self.push_class(sources[1], scalar_class(scalar))?;
                self.f.code.memory(store, offset);
                self.finish(target, scalar_class(scalar))
            }
            Intrinsic::CompareExchange(_, ty) => {
                if count != 3 {
                    return no("a compare-exchange without three operands");
                }
                let scalar = self.atomic_scalar(*ty)?;
                let class = scalar_class(scalar);
                if self.carried.threaded {
                    self.push_pointer(sources[0])?;
                    self.push_class(sources[1], class)?;
                    self.push_class(sources[2], class)?;
                    self.atomic(op::FE_COMPARE_EXCHANGE, scalar);
                    self.canonical(scalar);
                    return self.finish(target, class);
                }
                let store = self.store_op(scalar)?;
                let is_long = class == Class::I64;
                let old = self.temp(if is_long { ValType::I64 } else { ValType::I32 });
                let at = self.pointer_addr(sources[0])?;
                self.load(at, scalar)?;
                self.f.code.local_tee(old);
                self.push_class(sources[1], class)?;
                self.f.code.op(if is_long { op::I64_EQ } else { op::I32_EQ });
                self.f.code.if_();
                let offset = self.push_base(at);
                self.push_class(sources[2], class)?;
                self.f.code.memory(store, offset);
                self.f.code.end();
                self.f.code.local_get(old);
                self.finish(target, class)
            }
            Intrinsic::Fetch(operator, _, ty) => {
                if count != 2 {
                    return no("an atomic update without two operands");
                }
                let scalar = self.atomic_scalar(*ty)?;
                self.fetch_update(*operator, scalar, sources[0], sources[1])?;
                self.finish(target, scalar_class(scalar))
            }
            Intrinsic::Spawn => {
                if !self.carried.threaded {
                    self.carried.threaded = true;
                    self.changed = true;
                    self.f.code.i32_const(0);
                    return self.finish(target, Class::I32);
                }
                if count != 3 {
                    return no("a spawn without three operands");
                }
                self.push_class(sources[0], Class::I64)?;
                self.push_class(sources[1], Class::I64)?;
                self.push_class(sources[2], Class::I64)?;
                self.call_slot(self.runtime.spawn);
                self.finish(target, Class::I32)
            }
            Intrinsic::Wait => {
                if self.carried.threaded {
                    if count != 2 && count != 3 {
                        return no("a wait without two or three operands");
                    }
                    self.push_pointer(sources[0])?;
                    self.push_class(sources[1], Class::I32)?;
                    if count == 3 {
                        self.push_class(sources[2], Class::I64)?;
                    } else {
                        self.f.code.i64_const(-1);
                    }
                    self.f.code.atomic(op::FE_WAIT32, 2);
                    self.f.code.drop_();
                    return Ok(());
                }
                if count == 3 {
                    return Ok(());
                }
                if count != 2 {
                    return no("a wait without two or three operands");
                }
                let at = self.pointer_addr(sources[0])?;
                self.load(at, Scalar::Int(IntTy::U32))?;
                self.push_class(sources[1], Class::I32)?;
                self.f.code.op(op::I32_EQ);
                self.f.code.if_();
                let (address, size) = self.message("a wait that no other thread can end");
                self.f.code.i32_const(address as i32);
                self.f.code.i32_const(size as i32);
                self.f.code.call(crate::compiler::IMPORT_TRAP);
                self.f.code.unreachable();
                self.f.code.end();
                Ok(())
            }
            Intrinsic::SystemCall(call) => {
                let mut text = String::new();
                for byte in call.name() {
                    text.push(*byte as char);
                }
                let import = self.system_import(text.as_str(), count as u32);
                let mut index = 0;
                while index < count {
                    self.push_argument(sources[index])?;
                    index += 1;
                }
                match import {
                    Some(number) => self.f.code.call(number),
                    None => {
                        self.f.code.unreachable();
                        self.f.code.i64_const(0);
                    }
                }
                self.finish(target, Class::I64)
            }
        }
    }

    fn push_argument(&mut self, source: Operand) -> Lower<()> {
        let ty = self.operand_type(source)?;
        let class = self.info(ty)?.class;
        match class {
            Class::I64 => {
                self.push(source)?;
                Ok(())
            }
            Class::I32 => {
                let scalar = self.scalar(ty)?;
                self.push(source)?;
                if is_signed(scalar) {
                    self.f.code.op(op::I64_EXTEND_I32_S);
                } else {
                    self.f.code.op(op::I64_EXTEND_I32_U);
                }
                Ok(())
            }
            _ => no("a system call takes integers and pointers"),
        }
    }

    fn atomic_scalar(&mut self, ty: Ty) -> Lower<Scalar> {
        let scalar = self.scalar_of_ty(ty)?;
        match scalar_class(scalar) {
            Class::I32 | Class::I64 => Ok(scalar),
            _ => no("an atomic of this type"),
        }
    }

    fn atomic(&mut self, group: u32, scalar: Scalar) {
        let (member, align) = match scalar {
            Scalar::Bool | Scalar::Int(IntTy::U8) | Scalar::Int(IntTy::I8) => (2, 0),
            Scalar::Int(IntTy::U16) | Scalar::Int(IntTy::I16) => (3, 1),
            Scalar::Int(IntTy::U32) | Scalar::Int(IntTy::I32) => (0, 2),
            _ => (1, 3),
        };
        self.f.code.atomic(group + member, align);
    }

    fn fetch_update(
        &mut self,
        operator: BinaryOp,
        scalar: Scalar,
        pointer: Operand,
        operand: Operand,
    ) -> Lower<()> {
        let class = scalar_class(scalar);
        let is_long = class == Class::I64;
        let val = if is_long { ValType::I64 } else { ValType::I32 };
        let signed = is_signed(scalar);
        let threaded = self.carried.threaded;
        if threaded {
            let group = match operator {
                BinaryOp::Add(_) => Some(op::FE_ADD),
                BinaryOp::Sub(_) => Some(op::FE_SUB),
                BinaryOp::BitAnd => Some(op::FE_AND),
                BinaryOp::BitOr => Some(op::FE_OR),
                BinaryOp::BitXor => Some(op::FE_XOR),
                _ => None,
            };
            match group {
                Some(group) => {
                    self.push_pointer(pointer)?;
                    self.push_class(operand, class)?;
                    self.atomic(group, scalar);
                    self.canonical(scalar);
                    return Ok(());
                }
                None => {}
            }
        }
        let store = self.store_op(scalar)?;
        let old = self.temp(val);
        let other = self.temp(val);
        let at = self.pointer_addr(pointer)?;
        if threaded {
            self.f.code.loop_();
            let base = self.push_base(at);
            if base != 0 {
                return no("an atomic update at an offset");
            }
            self.atomic(op::FE_LOAD, scalar);
            self.canonical(scalar);
        } else {
            self.load(at, scalar)?;
        }
        self.f.code.local_set(old);
        self.push_class(operand, class)?;
        self.f.code.local_set(other);
        let offset = self.push_base(at);
        if threaded {
            self.f.code.local_get(old);
        }
        self.f.code.local_get(old);
        self.f.code.local_get(other);
        match operator {
            BinaryOp::Add(_) => self.f.code.op(if is_long { op::I64_ADD } else { op::I32_ADD }),
            BinaryOp::Sub(_) => self.f.code.op(if is_long { op::I64_SUB } else { op::I32_SUB }),
            BinaryOp::BitAnd => self.f.code.op(if is_long { op::I64_AND } else { op::I32_AND }),
            BinaryOp::BitOr => self.f.code.op(if is_long { op::I64_OR } else { op::I32_OR }),
            BinaryOp::BitXor => self.f.code.op(if is_long { op::I64_XOR } else { op::I32_XOR }),
            BinaryOp::BitNand => {
                if is_long {
                    self.f.code.op(op::I64_AND);
                    self.f.code.i64_const(-1);
                    self.f.code.op(op::I64_XOR);
                } else {
                    self.f.code.op(op::I32_AND);
                    self.f.code.i32_const(-1);
                    self.f.code.op(op::I32_XOR);
                }
            }
            BinaryOp::Min(_) | BinaryOp::Max(_) => {
                self.f.code.local_get(old);
                self.f.code.local_get(other);
                let wants_least = matches!(operator, BinaryOp::Min(_));
                let compare = match (is_long, signed, wants_least) {
                    (true, true, true) => op::I64_LE_S,
                    (true, false, true) => op::I64_LE_U,
                    (true, true, false) => op::I64_GE_S,
                    (true, false, false) => op::I64_GE_U,
                    (false, true, true) => op::I32_LE_S,
                    (false, false, true) => op::I32_LE_U,
                    (false, true, false) => op::I32_GE_S,
                    (false, false, false) => op::I32_GE_U,
                };
                self.f.code.op(compare);
                self.f.code.select();
            }
            _ => return no("an atomic update with this operator"),
        }
        if threaded {
            self.atomic(op::FE_COMPARE_EXCHANGE, scalar);
            self.canonical(scalar);
            self.f.code.local_get(old);
            self.f.code.op(if is_long { op::I64_NE } else { op::I32_NE });
            self.f.code.br_if(0);
            self.f.code.end();
        } else {
            self.f.code.memory(store, offset);
        }
        self.f.code.local_get(old);
        Ok(())
    }

    fn repeat(&mut self, array: Concrete, value: Operand, slot: Slot) -> Lower<()> {
        let info = self.info(array)?;
        if info.class == Class::Zero {
            return Ok(());
        }
        let (element, count) = match self.types.view(array) {
            View::Array(element, count) => (element, count),
            _ => return no("a repeat into a type that is not an array"),
        };
        let size = self.info(element)?.size;
        let to = match slot.class {
            Class::Memory => Addr::Frame(slot.index),
            _ => return no("a repeat into a scalar"),
        };
        let class = self.operand_class(value)?;
        match value {
            Operand::Constant(_, 0) => {
                if class == Class::Memory && !self.is_wide_type(element) {
                    return Ok(());
                }
                self.push_address(to);
                self.f.code.i32_const(0);
                self.f.code.i32_const(info.size as i32);
                self.f.code.memory_fill();
                return Ok(());
            }
            _ => {}
        }
        if size == 1 && class == Class::I32 {
            self.push_address(to);
            self.push(value)?;
            self.f.code.i32_const(info.size as i32);
            self.f.code.memory_fill();
            return Ok(());
        }
        if count <= 4 {
            let mut index = 0;
            while index < count {
                let at = self.offset(to, (index * size) as u32);
                self.move_operand(at, value)?;
                index += 1;
            }
            return Ok(());
        }
        let cursor = self.temp(ValType::I32);
        let end = self.temp(ValType::I32);
        self.push_address(to);
        self.f.code.local_tee(cursor);
        self.f.code.i32_const(info.size as i32);
        self.f.code.op(op::I32_ADD);
        self.f.code.local_set(end);
        self.f.code.loop_();
        self.move_operand(Addr::Local(cursor, 0), value)?;
        self.f.code.local_get(cursor);
        self.f.code.i32_const(size as i32);
        self.f.code.op(op::I32_ADD);
        self.f.code.local_tee(cursor);
        self.f.code.local_get(end);
        self.f.code.op(op::I32_LT_U);
        self.f.code.br_if(0);
        self.f.code.end();
        Ok(())
    }

    fn transmute(
        &mut self,
        origin: Concrete,
        goal: Concrete,
        source: Operand,
        slot: Slot,
        target: Local,
    ) -> Lower<()> {
        let from = self.info(origin)?;
        let to = self.info(goal)?;
        if to.class == Class::Zero || from.class == Class::Zero {
            return Ok(());
        }
        if from.class == to.class && from.class != Class::Memory {
            let class = self.push(source)?;
            if class == Class::I32 {
                let scalar = self.scalar(goal)?;
                self.canonical(scalar);
            }
            return self.finish(target, class);
        }
        if from.class == Class::Memory {
            let at = self.address(source)?;
            return self.fetch_into(at, goal, slot, target);
        }
        let scalar = self.scalar(origin)?;
        let store = self.store_op(scalar)?;
        if to.class == Class::Memory {
            let offset = self.push_base(Addr::Frame(slot.index));
            self.push(source)?;
            self.f.code.memory(store, offset);
            return Ok(());
        }
        let spill = self.frame_alloc(8, 8)?;
        let zero = self.push_base(Addr::Frame(spill));
        self.f.code.i64_const(0);
        self.f.code.memory(op::I64_STORE, zero);
        let offset = self.push_base(Addr::Frame(spill));
        self.push(source)?;
        self.f.code.memory(store, offset);
        self.fetch_into(Addr::Frame(spill), goal, slot, target)
    }

    fn funnel(&mut self, is_left: bool, sources: &Vec<Operand>) -> Lower<()> {
        let ty = self.operand_type(sources[0])?;
        let scalar = self.scalar(ty)?;
        let int = match scalar {
            Scalar::Int(int) => int,
            _ => return no("a funnel shift of values that are not integers"),
        };
        if is_wide(scalar) {
            return no("a 128-bit funnel shift");
        }
        let width = int.width();
        let high = self.temp(ValType::I64);
        let low = self.temp(ValType::I64);
        let amount = self.temp(ValType::I64);
        self.push_wide(sources[0])?;
        self.mask_wide(width);
        self.f.code.local_set(high);
        self.push_wide(sources[1])?;
        self.mask_wide(width);
        self.f.code.local_set(low);
        self.push_wide(sources[2])?;
        self.f.code.i64_const((width - 1) as i64);
        self.f.code.op(op::I64_AND);
        self.f.code.local_set(amount);
        let (first, second) = if is_left { (high, low) } else { (low, high) };
        self.f.code.local_get(first);
        self.f.code.local_get(amount);
        self.f.code.op(if is_left { op::I64_SHL } else { op::I64_SHR_U });
        self.f.code.local_get(second);
        if is_left {
            self.f.code.i64_const(1);
            self.f.code.op(op::I64_SHR_U);
        } else {
            self.f.code.i64_const(1);
            self.f.code.op(op::I64_SHL);
        }
        self.f.code.i64_const((width - 1) as i64);
        self.f.code.local_get(amount);
        self.f.code.op(op::I64_SUB);
        self.f.code.op(if is_left { op::I64_SHR_U } else { op::I64_SHL });
        self.f.code.op(op::I64_OR);
        if width < 64 {
            self.f.code.op(op::I32_WRAP_I64);
            self.canonical(scalar);
        }
        Ok(())
    }

    fn mask_wide(&mut self, width: u32) {
        if width < 64 {
            self.f.code.i64_const(((1u64 << width) - 1) as i64);
            self.f.code.op(op::I64_AND);
        }
    }

    fn push_extended(&mut self, source: Operand, signed: bool) -> Lower<()> {
        let class = self.push(source)?;
        match class {
            Class::I32 => {
                self.f.code.op(if signed { op::I64_EXTEND_I32_S } else { op::I64_EXTEND_I32_U });
                Ok(())
            }
            Class::I64 => Ok(()),
            _ => no("a wide operation on values that are not integers"),
        }
    }

    fn store_field(&mut self, to: Addr, field: (u64, Concrete), value: u32, is_long: bool) -> Lower<()> {
        let scalar = self.scalar(field.1)?;
        let store = self.store_op(scalar)?;
        let wants_long = scalar_class(scalar) == Class::I64;
        let part = match &self.f.pair_parts {
            Some(parts) => {
                let mut found = None;
                let mut index = 0;
                while index < parts.len() {
                    if parts[index].offset as u64 == field.0 {
                        found = Some(parts[index]);
                    }
                    index += 1;
                }
                match found {
                    Some(part) => Some(part),
                    None => return no("a pair kept in locals has no part for a field"),
                }
            }
            None => None,
        };
        match part {
            Some(part) => {
                self.f.code.local_get(value);
                if is_long && !wants_long {
                    self.f.code.op(op::I32_WRAP_I64);
                }
                if !is_long && wants_long {
                    self.f.code.op(op::I64_EXTEND_I32_U);
                }
                self.canonical(scalar);
                self.f.code.local_set(part.local);
                self.f.pair_stored += 1;
                return Ok(());
            }
            None => {}
        }
        let at = self.offset(to, field.0 as u32);
        let offset = self.push_base(at);
        self.f.code.local_get(value);
        if is_long && !wants_long {
            self.f.code.op(op::I32_WRAP_I64);
        }
        if !is_long && wants_long {
            self.f.code.op(op::I64_EXTEND_I32_U);
        }
        self.f.code.memory(store, offset);
        Ok(())
    }

    fn wide_op(
        &mut self,
        operation: WideOp,
        pair: Concrete,
        sources: &Vec<Operand>,
        to: Addr,
    ) -> Lower<()> {
        let ty = self.operand_type(sources[0])?;
        let scalar = self.scalar(ty)?;
        let int = match scalar {
            Scalar::Int(int) => int,
            _ => return no("a wide operation on values that are not integers"),
        };
        let first = self.field(pair, 0, 0)?;
        let second = self.field(pair, 0, 1)?;
        if is_wide(scalar) {
            return self.wide_op_long(operation, int, sources, to, first, second);
        }
        let width = int.width();
        let signed = int.is_signed();
        let more = sources.len() - 2;
        let a = self.temp(ValType::I64);
        let b = self.temp(ValType::I64);
        let r = self.temp(ValType::I64);
        let flag = self.temp(ValType::I32);
        self.push_extended(sources[0], signed)?;
        self.f.code.local_set(a);
        self.push_extended(sources[1], signed)?;
        self.f.code.local_set(b);

        match operation {
            WideOp::OverflowingAdd | WideOp::OverflowingSub | WideOp::OverflowingMul => {
                let is_add = operation == WideOp::OverflowingAdd;
                let is_sub = operation == WideOp::OverflowingSub;
                if more > 1 || (more == 1 && !is_add && !is_sub) {
                    return no("a wide operation with these extra operands");
                }
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                self.f.code.op(if is_add {
                    op::I64_ADD
                } else if is_sub {
                    op::I64_SUB
                } else {
                    op::I64_MUL
                });
                self.f.code.local_set(r);
                if width < 64 {
                    if more == 1 {
                        self.f.code.local_get(r);
                        self.push_extended(sources[2], false)?;
                        self.f.code.op(if is_add { op::I64_ADD } else { op::I64_SUB });
                        self.f.code.local_set(r);
                    }
                    self.f.code.local_get(r);
                    self.f.code.local_get(r);
                    self.f.code.op(op::I32_WRAP_I64);
                    self.canonical(scalar);
                    self.f.code.op(if signed { op::I64_EXTEND_I32_S } else { op::I64_EXTEND_I32_U });
                    self.f.code.op(op::I64_NE);
                    self.f.code.local_set(flag);
                } else {
                    if is_add {
                        if signed {
                            self.f.code.local_get(a);
                            self.f.code.local_get(r);
                            self.f.code.op(op::I64_XOR);
                            self.f.code.local_get(b);
                            self.f.code.local_get(r);
                            self.f.code.op(op::I64_XOR);
                            self.f.code.op(op::I64_AND);
                            self.f.code.i64_const(0);
                            self.f.code.op(op::I64_LT_S);
                        } else {
                            self.f.code.local_get(r);
                            self.f.code.local_get(a);
                            self.f.code.op(op::I64_LT_U);
                        }
                    } else if is_sub {
                        if signed {
                            self.f.code.local_get(a);
                            self.f.code.local_get(b);
                            self.f.code.op(op::I64_XOR);
                            self.f.code.local_get(a);
                            self.f.code.local_get(r);
                            self.f.code.op(op::I64_XOR);
                            self.f.code.op(op::I64_AND);
                            self.f.code.i64_const(0);
                            self.f.code.op(op::I64_LT_S);
                        } else {
                            self.f.code.local_get(a);
                            self.f.code.local_get(b);
                            self.f.code.op(op::I64_LT_U);
                        }
                    } else {
                        self.push_high(a, b, signed);
                        if signed {
                            self.f.code.local_get(r);
                            self.f.code.i64_const(63);
                            self.f.code.op(op::I64_SHR_S);
                        } else {
                            self.f.code.i64_const(0);
                        }
                        self.f.code.op(op::I64_NE);
                    }
                    self.f.code.local_set(flag);
                    if more == 1 {
                        let c = self.temp(ValType::I64);
                        self.push_extended(sources[2], false)?;
                        self.f.code.local_set(c);
                        self.f.code.local_get(r);
                        self.f.code.local_get(c);
                        self.f.code.op(if is_add { op::I64_ADD } else { op::I64_SUB });
                        self.f.code.local_get(r);
                        let compare = match (is_add, signed) {
                            (true, true) => op::I64_LT_S,
                            (true, false) => op::I64_LT_U,
                            (false, true) => op::I64_GT_S,
                            (false, false) => op::I64_GT_U,
                        };
                        self.f.code.op(compare);
                        self.f.code.local_get(flag);
                        self.f.code.op(if signed { op::I32_XOR } else { op::I32_OR });
                        self.f.code.local_set(flag);
                        self.f.code.local_get(r);
                        self.f.code.local_get(c);
                        self.f.code.op(if is_add { op::I64_ADD } else { op::I64_SUB });
                        self.f.code.local_set(r);
                    }
                }
                self.store_field(to, first, r, true)?;
                self.store_field(to, second, flag, false)
            }
            WideOp::WideningMul => {
                if more != 0 && more != 2 {
                    return no("a widening product with these extra operands");
                }
                let high = self.temp(ValType::I64);
                self.f.code.local_get(a);
                self.f.code.local_get(b);
                self.f.code.op(op::I64_MUL);
                self.f.code.local_set(r);
                if width < 64 {
                    if more == 2 {
                        self.f.code.local_get(r);
                        self.push_extended(sources[2], signed)?;
                        self.f.code.op(op::I64_ADD);
                        self.push_extended(sources[3], signed)?;
                        self.f.code.op(op::I64_ADD);
                        self.f.code.local_set(r);
                    }
                    self.f.code.local_get(r);
                    self.f.code.i64_const(width as i64);
                    self.f.code.op(if signed { op::I64_SHR_S } else { op::I64_SHR_U });
                    self.f.code.local_set(high);
                } else {
                    self.push_high(a, b, signed);
                    self.f.code.local_set(high);
                    if more == 2 {
                        if signed {
                            return no("a signed 64-bit widening product with addends");
                        }
                        let mut index = 2;
                        while index < 4 {
                            let c = self.temp(ValType::I64);
                            self.push_extended(sources[index], false)?;
                            self.f.code.local_set(c);
                            self.f.code.local_get(r);
                            self.f.code.local_get(c);
                            self.f.code.op(op::I64_ADD);
                            self.f.code.local_tee(r);
                            self.f.code.local_get(c);
                            self.f.code.op(op::I64_LT_U);
                            self.f.code.op(op::I64_EXTEND_I32_U);
                            self.f.code.local_get(high);
                            self.f.code.op(op::I64_ADD);
                            self.f.code.local_set(high);
                            index += 1;
                        }
                    }
                }
                self.store_field(to, first, r, true)?;
                self.store_field(to, second, high, true)
            }
            WideOp::WideningCarrylessMul => no("a carryless product"),
        }
    }

    pub fn push_high(&mut self, a: u32, b: u32, signed: bool) {
        self.f.code.local_get(a);
        self.f.code.local_get(b);
        self.call_slot(self.runtime.mul_high);
        if signed {
            self.f.code.local_get(a);
            self.f.code.i64_const(63);
            self.f.code.op(op::I64_SHR_S);
            self.f.code.local_get(b);
            self.f.code.op(op::I64_AND);
            self.f.code.op(op::I64_SUB);
            self.f.code.local_get(b);
            self.f.code.i64_const(63);
            self.f.code.op(op::I64_SHR_S);
            self.f.code.local_get(a);
            self.f.code.op(op::I64_AND);
            self.f.code.op(op::I64_SUB);
        }
    }
}
