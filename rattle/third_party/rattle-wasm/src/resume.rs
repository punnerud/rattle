use crate::classes::Class;
use crate::compiler::{ABORT_USER, Compiler, Label, Lower, no};
use crate::wasm::code::{ValType, op};
use mir::{Arm, Body, List, Local, Operand, Place, Rvalue, Statement};

pub fn labels_in(statement: &Statement<'_>, is_deep: bool, found: &mut Vec<u32>) {
    match statement {
        Statement::Label(number) => found.push(*number),
        Statement::Cond(_, on_true, on_false) => {
            labels_of(on_true, is_deep, found);
            labels_of(on_false, is_deep, found);
        }
        Statement::Switch(_, arms, otherwise) => {
            for arm in arms.clone() {
                labels_of(&arm.body, is_deep, found);
            }
            labels_of(otherwise, is_deep, found);
        }
        Statement::Block(inner) => labels_of(inner, is_deep, found),
        Statement::Loop(inner) => labels_of(inner, is_deep, found),
        Statement::WithStorage(_, _, inner) => {
            if is_deep {
                labels_of(inner, is_deep, found);
            }
        }
        Statement::WithWitness(_, _, _, _, inner) => {
            if is_deep {
                labels_of(inner, is_deep, found);
            }
        }
        _ => {}
    }
}

pub fn labels_of(body: &Body<'_>, is_deep: bool, found: &mut Vec<u32>) {
    for statement in body.clone() {
        labels_in(&statement, is_deep, found);
    }
}

fn set(table: &mut Vec<u32>, label: u32, depth: u32) {
    while table.len() <= label as usize {
        table.push(0);
    }
    table[label as usize] = depth;
}

impl<'p> Compiler<'p> {
    pub fn coroutine(&mut self, tag: &Place<'_>, local: Local, labels: u32, body: Body<'_>) {
        let mark = self.f.code.len();
        match self.enter(tag, local, labels, &body) {
            Ok(()) => self.body(body),
            Err(reason) => {
                self.f.code.bytes.truncate(mark);
                self.trap(reason.as_str());
            }
        }
    }

    fn enter(&mut self, tag: &Place<'_>, local: Local, labels: u32, body: &Body<'_>) -> Lower<()> {
        let mut reached: Vec<u32> = Vec::new();
        labels_of(body, false, &mut reached);
        let mut all: Vec<u32> = Vec::new();
        labels_of(body, true, &mut all);
        if all.len() != reached.len() {
            return no("a label under storage or a witness");
        }
        let mut is_found: Vec<bool> = Vec::new();
        let mut number = 0;
        while number < labels {
            is_found.push(false);
            number += 1;
        }
        for label in reached.iter() {
            if *label >= labels || is_found[*label as usize] {
                return no("a label with a wrong number");
            }
            is_found[*label as usize] = true;
        }

        let place = Place {
            pointer: tag.pointer,
            ty: tag.ty,
            projections: tag.projections.clone(),
        };
        self.assign(local, &Rvalue::Load(place))?;
        let resume = self.new_local(ValType::I32);
        match self.operand_class(Operand::Copy(local))? {
            Class::I32 => {
                self.push(Operand::Copy(local))?;
            }
            Class::I64 => {
                self.push(Operand::Copy(local))?;
                self.f.code.op(op::I32_WRAP_I64);
            }
            _ => return no("a coroutine's tag that is not an integer"),
        }
        self.f.code.local_tee(resume);
        self.f.code.i32_const(labels as i32);
        self.f.code.op(op::I32_GE_U);
        number = 0;
        while number < labels {
            if !is_found[number as usize] {
                self.f.code.local_get(resume);
                self.f.code.i32_const(number as i32);
                self.f.code.op(op::I32_EQ);
                self.f.code.op(op::I32_OR);
            }
            number += 1;
        }
        self.f.code.if_();
        self.abort(ABORT_USER);
        self.f.code.end();
        self.f.resume = resume;
        self.f.is_resumed = true;
        Ok(())
    }

    pub fn arrive(&mut self) {
        if self.f.is_resumed {
            self.f.code.i32_const(-1);
            self.f.code.local_set(self.f.resume);
        }
    }

    pub fn resumed_body(&mut self, body: Body<'_>) {
        let mut entries: Vec<(usize, Vec<u32>)> = Vec::new();
        let mut position: usize = 0;
        for statement in body.clone() {
            let mut found: Vec<u32> = Vec::new();
            labels_in(&statement, false, &mut found);
            if !found.is_empty() {
                entries.push((position, found));
            }
            position += 1;
        }

        let count = entries.len();
        let mut table: Vec<u32> = Vec::new();
        let mut index = 0;
        while index < count {
            for label in entries[index].1.iter() {
                set(&mut table, *label, index as u32 + 1);
            }
            index += 1;
        }
        index = 0;
        while index <= count {
            self.f.code.block();
            self.f.control.push(Label::Other);
            index += 1;
        }
        self.f.code.local_get(self.f.resume);
        self.f.code.br_table(table.as_slice(), 0);
        self.f.code.end();
        self.f.control.pop();

        let mut next = 0;
        position = 0;
        for statement in body {
            while next < count && entries[next].0 == position {
                self.f.code.end();
                self.f.control.pop();
                next += 1;
            }
            self.guarded(&statement);
            position += 1;
        }
        while next < count {
            self.f.code.end();
            self.f.control.pop();
            next += 1;
        }
    }

    fn is_one_of(&mut self, labels: &Vec<u32>) {
        let mut index = 0;
        while index < labels.len() {
            self.f.code.local_get(self.f.resume);
            self.f.code.i32_const(labels[index] as i32);
            self.f.code.op(op::I32_EQ);
            if index > 0 {
                self.f.code.op(op::I32_OR);
            }
            index += 1;
        }
    }

    pub fn steer_cond(&mut self, on_true: &Body<'_>, on_false: &Body<'_>) {
        if !self.f.is_resumed {
            return;
        }
        let mut inside: Vec<u32> = Vec::new();
        labels_of(on_false, false, &mut inside);
        if !inside.is_empty() {
            self.f.code.i32_const(0);
            self.is_one_of(&inside);
            self.f.code.op(op::I32_EQZ);
            self.f.code.op(op::SELECT);
        }
        inside = Vec::new();
        labels_of(on_true, false, &mut inside);
        if !inside.is_empty() {
            self.f.code.i32_const(1);
            self.is_one_of(&inside);
            self.f.code.op(op::I32_EQZ);
            self.f.code.op(op::SELECT);
        }
    }

    pub fn steer_switch(&mut self, arms: &List<'_, Arm<'_>>, otherwise: &Body<'_>) {
        if !self.f.is_resumed {
            return;
        }
        let mut table: Vec<u32> = Vec::new();
        let mut number = 0;
        for arm in arms.clone() {
            let mut inside: Vec<u32> = Vec::new();
            labels_of(&arm.body, false, &mut inside);
            for label in inside.iter() {
                set(&mut table, *label, number + 1);
            }
            number += 1;
        }
        let mut inside: Vec<u32> = Vec::new();
        labels_of(otherwise, false, &mut inside);
        for label in inside.iter() {
            set(&mut table, *label, number + 1);
        }
        if table.is_empty() {
            return;
        }
        self.f.code.block();
        self.f.code.local_get(self.f.resume);
        self.f.code.br_table(table.as_slice(), 0);
        self.f.code.end();
    }
}
