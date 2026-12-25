use crate::classes::Class;
use crate::compiler::{Addr, Compiler, Instance, Job, Key, Lower, SHAPE_FOREIGN, no};
use crate::parts::{Passing, leaf_type};
use crate::wasm::code::{ValType, op};
use crate::wasm::module::FuncType;
use base::ItemId;
use layout::Concrete;
use mir::{FunctionRef, GenericArg, List, Local, Operand};

const MOST_COPIES: u32 = 1024;

impl<'p> Compiler<'p> {
    pub fn instance(&mut self, id: ItemId, args: Vec<Concrete>) -> Lower<u32> {
        match self.instances.get(&id) {
            Some(known) => {
                let mut index = 0;
                while index < known.len() {
                    if known[index].args == args {
                        return Ok(known[index].slot);
                    }
                    index += 1;
                }
            }
            None => {}
        }
        if self.program.function(id).is_none() {
            return Err(format!("no body for {}", self.program.item_name(id)));
        }
        let again = match self.compiling {
            Some(now) => now == id,
            None => false,
        };
        if again {
            let mut waiting = 0;
            let mut index = 0;
            while index < self.later.len() {
                if self.later[index].id == id {
                    waiting += 1;
                }
                index += 1;
            }
            if waiting >= MOST_COPIES {
                return no("a generic function that calls itself at more types than this backend copies it for");
            }
        }
        let type_index = self.signature(id, &args)?;
        let name = self.program.function_name(id);
        let slot = self
            .module
            .declare_function(name.as_str(), &FuncType::new(Vec::new(), Vec::new()));
        self.module.set_function_type(slot, type_index);
        let entry = Instance {
            args: args.clone(),
            slot,
        };
        match self.instances.get_mut(&id) {
            Some(known) => known.push(entry),
            None => {
                let mut known: Vec<Instance> = Vec::new();
                known.push(entry);
                self.instances.insert(id, known);
            }
        }
        if again {
            self.later.push(Job { id, args, slot });
        } else {
            self.queue.push(Job { id, args, slot });
        }
        Ok(slot)
    }

    pub fn method(
        &mut self,
        witness: Concrete,
        trait_id: ItemId,
        index: u32,
        more: &Vec<Concrete>,
    ) -> Lower<u32> {
        if !self.is_witness_of(witness, trait_id) {
            return no("a method of a witness for another trait");
        }
        let (id, mut args) = match self.types.method(witness, trait_id, index) {
            Ok(found) => found,
            Err(_) => return no("a witness has no such method"),
        };
        let mut position = 0;
        while position < more.len() {
            args.push(more[position]);
            position += 1;
        }
        self.instance(id, args)
    }

    fn site_type(&mut self, target: Local, operands: &Vec<Operand>) -> Lower<u32> {
        let ty = self.site(target, operands)?;
        Ok(self.module.type_index(&ty))
    }

    /// Calls a function of an `extern "Rust"` block, which the host gives as the import `foreign.SYMBOL`.
    /// It takes and returns what a Rattle function of the same header would, so its pointers are ours.
    fn call_shim(&mut self, target: Local, symbol: &str, operands: &Vec<Operand>) -> Lower<()> {
        let ty = self.site(target, operands)?;
        let import = self.import_as(symbol, operands.len() as u32, SHAPE_FOREIGN, ty);
        self.push_arguments(target, operands)?;
        match import {
            Some(number) => self.f.code.call(number),
            None => self.f.code.unreachable(),
        }
        self.take_result(target)
    }

    fn site(&mut self, target: Local, operands: &Vec<Operand>) -> Lower<FuncType> {
        let mut params: Vec<ValType> = Vec::new();
        let mut results: Vec<ValType> = Vec::new();
        let slot = self.slot(target)?;
        match self.passing(slot.ty)? {
            Passing::Nothing => {}
            Passing::Pointer => params.push(ValType::I32),
            Passing::Value(val_type) => results.push(val_type),
            Passing::Leaves(leaves) => {
                let mut position = 0;
                while position < leaves.len() {
                    results.push(leaf_type(leaves[position]));
                    position += 1;
                }
            }
        }
        let mut index = 0;
        while index < operands.len() {
            let ty = self.operand_type(operands[index])?;
            match self.passing(ty)? {
                Passing::Nothing => {}
                Passing::Pointer => params.push(ValType::I32),
                Passing::Value(val_type) => params.push(val_type),
                Passing::Leaves(leaves) => {
                    let mut position = 0;
                    while position < leaves.len() {
                        params.push(leaf_type(leaves[position]));
                        position += 1;
                    }
                }
            }
            index += 1;
        }
        Ok(FuncType::new(params, results))
    }

    fn push_arguments(&mut self, target: Local, operands: &Vec<Operand>) -> Lower<()> {
        let slot = self.slot(target)?;
        if slot.class == Class::Memory && slot.parts == 0 {
            self.push_address(Addr::Frame(slot.index));
        }
        let mut index = 0;
        while index < operands.len() {
            let operand = operands[index];
            let ty = self.operand_type(operand)?;
            match self.passing(ty)? {
                Passing::Nothing => {}
                Passing::Pointer => {
                    let from = self.address(operand)?;
                    self.push_address(from);
                }
                Passing::Value(_) => {
                    self.push(operand)?;
                }
                Passing::Leaves(leaves) => match self.operand_parts(operand) {
                    Some(parts) => self.push_parts(&parts),
                    None => self.push_zero_leaves(&leaves),
                },
            }
            index += 1;
        }
        Ok(())
    }

    fn take_result(&mut self, target: Local) -> Lower<()> {
        let slot = self.slot(target)?;
        match slot.class {
            Class::Zero => Ok(()),
            Class::Memory => {
                match self.parts(slot) {
                    Some(parts) => {
                        self.pop_parts(&parts);
                        self.f.direct = true;
                    }
                    None => {}
                }
                Ok(())
            }
            _ => self.store_local(target),
        }
    }

    pub fn call(
        &mut self,
        target: Local,
        callee: &FunctionRef<'_>,
        operands: &List<'_, Operand>,
    ) -> Lower<()> {
        let mut sources: Vec<Operand> = Vec::new();
        for operand in operands.clone() {
            sources.push(operand);
        }
        match callee {
            FunctionRef::Function(id, generic) => {
                match self.program.shim(*id) {
                    Some(symbol) => return self.call_shim(target, symbol.as_str(), &sources),
                    None => {}
                }
                let args = self.known_all(generic)?;
                let slot = self.instance(*id, args)?;
                self.push_arguments(target, &sources)?;
                self.call_slot(slot);
                self.take_result(target)
            }
            FunctionRef::Method(source, trait_id, index, generic) => {
                let more = self.known_all(generic)?;
                match source {
                    GenericArg::Known(term) => {
                        let witness = self.lookup(*term)?;
                        let slot = self.method(witness, *trait_id, *index, &more)?;
                        self.push_arguments(target, &sources)?;
                        self.call_slot(slot);
                        self.take_result(target)
                    }
                    GenericArg::FromTable(table) => {
                        let key = Key::Method(None, *trait_id, *index, more);
                        self.call_through(target, &sources, *table, key)
                    }
                    GenericArg::TablePart(table, part) => {
                        let key = Key::Method(Some(*part), *trait_id, *index, more);
                        self.call_through(target, &sources, *table, key)
                    }
                }
            }
            FunctionRef::Indirect(pointer) => {
                let type_index = self.site_type(target, &sources)?;
                self.push_arguments(target, &sources)?;
                self.push_pointer(*pointer)?;
                self.f.code.call_indirect(type_index);
                self.take_result(target)
            }
            FunctionRef::IndirectC(_) => no("foreign functions are outside v0"),
        }
    }

    fn call_through(
        &mut self,
        target: Local,
        sources: &Vec<Operand>,
        table: Operand,
        key: Key,
    ) -> Lower<()> {
        let type_index = self.site_type(target, sources)?;
        self.push_arguments(target, sources)?;
        self.push_row_entry(table, key)?;
        self.f.code.call_indirect(type_index);
        self.take_result(target)
    }

    pub fn function_pointer(&mut self, callee: &FunctionRef<'_>) -> Lower<()> {
        match callee {
            FunctionRef::Function(id, generic) => {
                let args = self.known_all(generic)?;
                let slot = self.instance(*id, args)?;
                let element = self.table_index(slot);
                self.f.code.i64_const(element as i64);
                Ok(())
            }
            FunctionRef::Method(source, trait_id, index, generic) => {
                let more = self.known_all(generic)?;
                match source {
                    GenericArg::Known(term) => {
                        let witness = self.lookup(*term)?;
                        let slot = self.method(witness, *trait_id, *index, &more)?;
                        let element = self.table_index(slot);
                        self.f.code.i64_const(element as i64);
                        Ok(())
                    }
                    GenericArg::FromTable(table) => {
                        self.push_row_entry(*table, Key::Method(None, *trait_id, *index, more))?;
                        self.f.code.op(op::I64_EXTEND_I32_U);
                        Ok(())
                    }
                    GenericArg::TablePart(table, part) => {
                        let key = Key::Method(Some(*part), *trait_id, *index, more);
                        self.push_row_entry(*table, key)?;
                        self.f.code.op(op::I64_EXTEND_I32_U);
                        Ok(())
                    }
                }
            }
            FunctionRef::Indirect(pointer) => {
                self.push_class(*pointer, Class::I64)?;
                Ok(())
            }
            FunctionRef::IndirectC(_) => no("foreign functions are outside v0"),
        }
    }
}
