use crate::classes::{Class, Scalar, load_op, scalar_bytes, scalar_class, store_op};
use crate::compiler::{Addr, Compiler, Lower, Slot, no};
use crate::wasm::code::ValType;
use layout::{Concrete, View};
use mir::Operand;

pub const MOST_LEAVES: usize = 8;

#[derive(Clone, Copy)]
pub struct Leaf {
    pub offset: u32,
    pub scalar: Scalar,
}

#[derive(Clone, Copy)]
pub struct Part {
    pub offset: u32,
    pub scalar: Scalar,
    pub local: u32,
}

pub enum Passing {
    Nothing,
    Value(ValType),
    Leaves(Vec<Leaf>),
    Pointer,
}

pub fn leaf_type(leaf: Leaf) -> ValType {
    match scalar_class(leaf.scalar).val_type() {
        Some(val_type) => val_type,
        None => ValType::I32,
    }
}

impl<'p> Compiler<'p> {
    pub fn leaves(&mut self, ty: Concrete) -> Option<Vec<Leaf>> {
        match self.leaf_memo.get(&ty) {
            Some(found) => return found.clone(),
            None => {}
        }
        let mut found: Vec<Leaf> = Vec::new();
        let answer = match self.gather(ty, 0, &mut found, 0) {
            Some(_) => {
                if found.is_empty() {
                    None
                } else {
                    Some(found)
                }
            }
            None => None,
        };
        self.leaf_memo.insert(ty, answer.clone());
        answer
    }

    fn gather(&mut self, ty: Concrete, base: u32, found: &mut Vec<Leaf>, depth: u32) -> Option<u64> {
        if depth > 6 {
            return None;
        }
        let info = match self.info(ty) {
            Ok(info) => info,
            Err(_) => return None,
        };
        if info.class == Class::Zero {
            return Some(0);
        }
        if info.size > 64 {
            return None;
        }
        match self.types.view(ty) {
            View::Scalar(_) => {
                let scalar = match self.scalar(ty) {
                    Ok(scalar) => scalar,
                    Err(_) => return None,
                };
                if scalar_class(scalar).val_type().is_none() {
                    return None;
                }
                if found.len() >= MOST_LEAVES {
                    return None;
                }
                found.push(Leaf { offset: base, scalar });
                Some(scalar_bytes(scalar))
            }
            View::MaybeUninit(inner) => {
                let covered = self.gather(inner, base, found, depth + 1)?;
                if covered == info.size { Some(covered) } else { None }
            }
            View::Instance(_) => {
                let mut fields: Vec<(u64, Concrete)> = Vec::new();
                match self.types.try_shape(ty) {
                    Some(shape) => {
                        if shape.variant_count() != 1 {
                            return None;
                        }
                        if shape.tag_of_variant(0).is_some() {
                            return None;
                        }
                        let count = match shape.field_count(0) {
                            Some(count) => count,
                            None => return None,
                        };
                        let mut index = 0;
                        while index < count {
                            match shape.field(0, index) {
                                Some(field) => fields.push(field),
                                None => return None,
                            }
                            index += 1;
                        }
                    }
                    None => return None,
                }
                let mut covered: u64 = 0;
                let mut index = 0;
                while index < fields.len() {
                    let (offset, field) = fields[index];
                    covered += self.gather(field, base + offset as u32, found, depth + 1)?;
                    index += 1;
                }
                Some(covered)
            }
            _ => None,
        }
    }

    pub fn passing(&mut self, ty: Concrete) -> Lower<Passing> {
        let info = self.info(ty)?;
        match info.class {
            Class::Zero => Ok(Passing::Nothing),
            Class::Memory => match self.leaves(ty) {
                Some(leaves) => Ok(Passing::Leaves(leaves)),
                None => Ok(Passing::Pointer),
            },
            class => match class.val_type() {
                Some(val_type) => Ok(Passing::Value(val_type)),
                None => Ok(Passing::Nothing),
            },
        }
    }

    pub fn new_parts(&mut self, leaves: &Vec<Leaf>, first_local: Option<u32>) -> u32 {
        let mut parts: Vec<Part> = Vec::new();
        let mut index = 0;
        while index < leaves.len() {
            let leaf = leaves[index];
            let local = match first_local {
                Some(first) => first + index as u32,
                None => self.new_local(leaf_type(leaf)),
            };
            parts.push(Part { offset: leaf.offset, scalar: leaf.scalar, local });
            index += 1;
        }
        self.f.parts.push(parts);
        self.f.parts.len() as u32
    }

    pub fn parts(&self, slot: Slot) -> Option<Vec<Part>> {
        if slot.parts == 0 {
            return None;
        }
        Some(self.f.parts[(slot.parts - 1) as usize].clone())
    }

    pub fn operand_parts(&self, operand: Operand) -> Option<Vec<Part>> {
        match operand {
            Operand::Copy(local) => match self.slot(local) {
                Ok(slot) => self.parts(slot),
                Err(_) => None,
            },
            _ => None,
        }
    }

    pub fn store_parts(&mut self, to: Addr, parts: &Vec<Part>) -> Lower<()> {
        let mut index = 0;
        while index < parts.len() {
            let part = parts[index];
            let store = match store_op(part.scalar) {
                Some(store) => store,
                None => return no("a part has no store"),
            };
            let at = self.offset(to, part.offset);
            let offset = self.push_base(at);
            self.f.code.local_get(part.local);
            self.f.code.memory(store, offset);
            index += 1;
        }
        Ok(())
    }

    pub fn load_parts(&mut self, from: Addr, parts: &Vec<Part>) -> Lower<()> {
        let mut index = 0;
        while index < parts.len() {
            let part = parts[index];
            let load = match load_op(part.scalar) {
                Some(load) => load,
                None => return no("a part has no load"),
            };
            let at = self.offset(from, part.offset);
            let offset = self.push_base(at);
            self.f.code.memory(load, offset);
            self.f.code.local_set(part.local);
            index += 1;
        }
        Ok(())
    }

    pub fn copy_parts(&mut self, to: &Vec<Part>, to_base: u32, from: &Vec<Part>, from_base: u32, size: u64) -> Lower<()> {
        let mut moved = 0;
        let mut index = 0;
        while index < from.len() {
            let source = from[index];
            index += 1;
            if source.offset < from_base || (source.offset - from_base) as u64 >= size {
                continue;
            }
            let wanted = source.offset - from_base + to_base;
            let mut target: Option<Part> = None;
            let mut position = 0;
            while position < to.len() {
                if to[position].offset == wanted {
                    target = Some(to[position]);
                }
                position += 1;
            }
            match target {
                Some(part) => {
                    if scalar_class(part.scalar) != scalar_class(source.scalar) {
                        return no("two parts at one place have different classes");
                    }
                    if part.local != source.local {
                        self.f.code.local_get(source.local);
                        self.f.code.local_set(part.local);
                    }
                    moved += 1;
                }
                None => return no("a part has no place in its target"),
            }
        }
        if moved == 0 && size > 0 {
            return no("no part was moved");
        }
        Ok(())
    }

    pub fn part_at(&self, parts: &Vec<Part>, offset: u32) -> Lower<Part> {
        let mut index = 0;
        while index < parts.len() {
            if parts[index].offset == offset {
                return Ok(parts[index]);
            }
            index += 1;
        }
        no("a value kept in locals has no part at an offset")
    }

    pub fn spill(&mut self, slot: Slot) -> Lower<()> {
        match self.parts(slot) {
            Some(parts) => self.store_parts(Addr::Frame(slot.index), &parts),
            None => Ok(()),
        }
    }

    pub fn reload(&mut self, slot: Slot) -> Lower<()> {
        match self.parts(slot) {
            Some(parts) => self.load_parts(Addr::Frame(slot.index), &parts),
            None => Ok(()),
        }
    }

    pub fn push_parts(&mut self, parts: &Vec<Part>) {
        let mut index = 0;
        while index < parts.len() {
            self.f.code.local_get(parts[index].local);
            index += 1;
        }
    }

    pub fn pop_parts(&mut self, parts: &Vec<Part>) {
        let mut index = parts.len();
        while index > 0 {
            index -= 1;
            self.f.code.local_set(parts[index].local);
        }
    }

    pub fn push_zero_leaves(&mut self, leaves: &Vec<Leaf>) {
        let mut index = 0;
        while index < leaves.len() {
            match leaf_type(leaves[index]) {
                ValType::I32 => self.f.code.i32_const(0),
                ValType::I64 => self.f.code.i64_const(0),
                ValType::F32 => self.f.code.f32_const_bits(0),
                ValType::F64 => self.f.code.f64_const_bits(0),
            }
            index += 1;
        }
    }
}
