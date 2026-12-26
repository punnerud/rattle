// Modified for Rattle MPE: the whole address is added in 64 bits and then checked. See README.md.
use crate::classes::Class;
use crate::compiler::{Addr, Compiler, Lower, no};
use crate::wasm::code::{ValType, op};
use layout::{Concrete, View};
use mir::{Operand, Place, Projection};

impl<'p> Compiler<'p> {
    pub fn field(&mut self, ty: Concrete, variant: u32, index: u64) -> Lower<(u64, Concrete)> {
        self.info(ty)?;
        match self.types.try_shape(ty) {
            Some(shape) => match shape.field(variant, index) {
                Some(found) => Ok(found),
                None => no("a variant has no such field"),
            },
            None => no("a type has no fields"),
        }
    }

    pub fn element_of(&mut self, ty: Concrete) -> Lower<(Concrete, u64, u64)> {
        let (element, count) = match self.types.view(ty) {
            View::Array(element, count) => (element, count),
            View::Simd(element, count) => (element, count),
            _ => return no("an index into a type that is not an array"),
        };
        let size = self.info(element)?.size;
        Ok((element, size, count))
    }

    pub fn place_wide(&mut self, place: &Place<'_>) -> Lower<(u64, Concrete)> {
        self.push_class(place.pointer, Class::I64)?;
        let mut ty = self.resolve(place.ty)?;
        let mut offset: u64 = 0;
        for projection in place.projections.clone() {
            match projection {
                Projection::Field(variant, index) => {
                    let (more, field) = self.field(ty, variant, index as u64)?;
                    offset = offset.wrapping_add(more);
                    ty = field;
                }
                Projection::Element(index) => {
                    let (element, size, _) = self.element_of(ty)?;
                    self.scaled(index, size, &mut offset)?;
                    ty = element;
                }
                Projection::Further(count) => {
                    let size = self.info(ty)?.size;
                    self.scaled(count, size, &mut offset)?;
                }
                Projection::Unaligned => {}
            }
        }
        Ok((offset, ty))
    }

    fn scaled(&mut self, count: Operand, size: u64, offset: &mut u64) -> Lower<()> {
        match count {
            Operand::Constant(_, bits) => {
                *offset = offset.wrapping_add(bits.wrapping_mul(size));
            }
            _ => {
                if size == 0 {
                    return Ok(());
                }
                self.push_class(count, Class::I64)?;
                if size != 1 {
                    self.f.code.i64_const(size as i64);
                    self.f.code.op(op::I64_MUL);
                }
                self.f.code.op(op::I64_ADD);
            }
        }
        Ok(())
    }

    pub fn place(&mut self, place: &Place<'_>) -> Lower<(Addr, Concrete)> {
        let (offset, ty) = self.place_wide(place)?;
        if offset != 0 {
            self.f.code.i64_const(offset as i64);
            self.f.code.op(op::I64_ADD);
        }
        self.narrow();
        let local = self.temp(ValType::I32);
        self.f.code.local_set(local);
        Ok((Addr::Local(local, 0), ty))
    }

    pub fn place_address(&mut self, place: &Place<'_>) -> Lower<()> {
        let (offset, _) = self.place_wide(place)?;
        if offset != 0 {
            self.f.code.i64_const(offset as i64);
            self.f.code.op(op::I64_ADD);
        }
        Ok(())
    }

    pub fn variant(&mut self, from: Addr, ty: Concrete) -> Lower<()> {
        self.info(ty)?;
        let mut tags: Vec<(u32, u64)> = Vec::new();
        let (count, untagged, tag_offset, tag_size) = match self.types.try_shape(ty) {
            Some(shape) => {
                let count = shape.variant_count();
                let mut variant = 0;
                while variant < count {
                    match shape.tag_of_variant(variant) {
                        Some(number) => tags.push((variant, number)),
                        None => {}
                    }
                    variant += 1;
                }
                (count, shape.untagged(), shape.tag().offset(), shape.tag().size())
            }
            None => return no("a type has no variants"),
        };
        if tags.is_empty() {
            let only = match untagged {
                Some(variant) => variant,
                None => 0,
            };
            self.f.code.i32_const(only as i32);
            return Ok(());
        }

        let is_long = tag_size == 8;
        let load = match tag_size {
            1 => op::I32_LOAD8_U,
            2 => op::I32_LOAD16_U,
            4 => op::I32_LOAD,
            8 => op::I64_LOAD,
            _ => return no("a tag of an odd size"),
        };
        let at = self.offset(from, tag_offset as u32);
        let offset = self.push_base(at);
        self.f.code.memory(load, offset);

        let mut is_identity = untagged.is_none() && tags.len() == count as usize;
        for tag in tags.iter() {
            if tag.1 != tag.0 as u64 {
                is_identity = false;
            }
        }
        if is_identity {
            if is_long {
                self.f.code.op(op::I32_WRAP_I64);
            }
            return Ok(());
        }

        let number = self.temp(if is_long { ValType::I64 } else { ValType::I32 });
        self.f.code.local_set(number);
        let otherwise = match untagged {
            Some(variant) => variant,
            None => 0,
        };
        self.f.code.i32_const(otherwise as i32);
        for tag in tags.iter() {
            self.f.code.i32_const(tag.0 as i32);
            self.f.code.local_get(number);
            if is_long {
                self.f.code.i64_const(tag.1 as i64);
                self.f.code.op(op::I64_NE);
            } else {
                self.f.code.i32_const(tag.1 as u32 as i32);
                self.f.code.op(op::I32_NE);
            }
            self.f.code.select();
        }
        Ok(())
    }

    pub fn write_tag(&mut self, to: Addr, ty: Concrete, variant: u32) -> Lower<()> {
        let found = match self.types.try_shape(ty) {
            Some(shape) => match shape.tag_of_variant(variant) {
                Some(number) => Some((number, shape.tag().offset(), shape.tag().size())),
                None => None,
            },
            None => None,
        };
        let (number, tag_offset, tag_size) = match found {
            Some(found) => found,
            None => return Ok(()),
        };
        let at = self.offset(to, tag_offset as u32);
        let offset = self.push_base(at);
        match tag_size {
            1 => {
                self.f.code.i32_const(number as u32 as i32);
                self.f.code.memory(op::I32_STORE8, offset);
            }
            2 => {
                self.f.code.i32_const(number as u32 as i32);
                self.f.code.memory(op::I32_STORE16, offset);
            }
            4 => {
                self.f.code.i32_const(number as u32 as i32);
                self.f.code.memory(op::I32_STORE, offset);
            }
            8 => {
                self.f.code.i64_const(number as i64);
                self.f.code.memory(op::I64_STORE, offset);
            }
            _ => return no("a tag of an odd size"),
        }
        Ok(())
    }
}
