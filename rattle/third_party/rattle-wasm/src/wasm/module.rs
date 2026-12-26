use crate::wasm::code::{Code, ValType, op};
use crate::wasm::leb;

const SECTION_CUSTOM: u8 = 0;
const SECTION_TYPE: u8 = 1;
const SECTION_IMPORT: u8 = 2;
const SECTION_FUNCTION: u8 = 3;
const SECTION_TABLE: u8 = 4;
const SECTION_MEMORY: u8 = 5;
const SECTION_GLOBAL: u8 = 6;
const SECTION_EXPORT: u8 = 7;
const SECTION_ELEMENT: u8 = 9;
const SECTION_CODE: u8 = 10;
const SECTION_DATA: u8 = 11;
const SECTION_DATA_COUNT: u8 = 12;

const EXPORT_FUNCTION: u8 = 0;
const EXPORT_MEMORY: u8 = 2;
const EXPORT_GLOBAL: u8 = 3;

pub const PAGE_BYTES: u64 = 65536;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FuncType {
    pub params: Vec<ValType>,
    pub results: Vec<ValType>,
}

impl FuncType {
    pub fn new(params: Vec<ValType>, results: Vec<ValType>) -> FuncType {
        FuncType { params, results }
    }
}

pub struct Import {
    pub module: String,
    pub name: String,
    pub type_index: u32,
}

pub struct Function {
    pub type_index: u32,
    pub name: String,
    pub locals: Vec<ValType>,
    pub code: Code,
    pub is_defined: bool,
}

pub struct Global {
    pub ty: ValType,
    pub is_mutable: bool,
    pub initial: i64,
}

pub struct Export {
    pub name: String,
    pub kind: u8,
    pub index: u32,
}

pub struct Data {
    pub offset: u32,
    pub bytes: Vec<u8>,
}

pub struct Module {
    types: Vec<FuncType>,
    imports: Vec<Import>,
    functions: Vec<Function>,
    globals: Vec<Global>,
    exports: Vec<Export>,
    elements: Vec<u32>,
    data: Vec<Data>,
    pub memory_pages: u32,
    pub memory_max_pages: u32,
    pub is_shared: bool,
}

impl Module {
    pub fn new() -> Module {
        Module {
            types: Vec::new(),
            imports: Vec::new(),
            functions: Vec::new(),
            globals: Vec::new(),
            exports: Vec::new(),
            elements: Vec::new(),
            data: Vec::new(),
            memory_pages: 1,
            memory_max_pages: 65536,
            is_shared: false,
        }
    }

    pub fn type_index(&mut self, ty: &FuncType) -> u32 {
        let mut index = 0;
        while index < self.types.len() {
            if self.types[index] == *ty {
                return index as u32;
            }
            index += 1;
        }
        self.types.push(ty.clone());
        (self.types.len() - 1) as u32
    }

    pub fn func_type(&self, index: u32) -> &FuncType {
        &self.types[index as usize]
    }

    pub fn import_count(&self) -> u32 {
        self.imports.len() as u32
    }

    pub fn add_import(&mut self, module: &str, name: &str, ty: &FuncType) -> u32 {
        let type_index = self.type_index(ty);
        self.imports.push(Import {
            module: String::from(module),
            name: String::from(name),
            type_index,
        });
        (self.imports.len() - 1) as u32
    }

    pub fn find_import(&self, module: &str, name: &str) -> Option<u32> {
        let mut index = 0;
        while index < self.imports.len() {
            let import = &self.imports[index];
            if import.module.as_str() == module && import.name.as_str() == name {
                return Some(index as u32);
            }
            index += 1;
        }
        None
    }

    pub fn import_type(&self, index: u32) -> u32 {
        self.imports[index as usize].type_index
    }

    pub fn declare_function(&mut self, name: &str, ty: &FuncType) -> u32 {
        let type_index = self.type_index(ty);
        self.functions.push(Function {
            type_index,
            name: String::from(name),
            locals: Vec::new(),
            code: Code::new(),
            is_defined: false,
        });
        (self.functions.len() - 1) as u32
    }

    pub fn define_function(&mut self, slot: u32, locals: Vec<ValType>, code: Code) {
        let function = &mut self.functions[slot as usize];
        function.locals = locals;
        function.code = code;
        function.is_defined = true;
    }

    pub fn set_function_type(&mut self, slot: u32, type_index: u32) {
        self.functions[slot as usize].type_index = type_index;
    }

    pub fn function_count(&self) -> u32 {
        self.functions.len() as u32
    }

    pub fn function_type(&self, slot: u32) -> u32 {
        self.functions[slot as usize].type_index
    }

    pub fn add_global(&mut self, ty: ValType, is_mutable: bool, initial: i64) -> u32 {
        self.globals.push(Global {
            ty,
            is_mutable,
            initial,
        });
        (self.globals.len() - 1) as u32
    }

    pub fn set_global_initial(&mut self, index: u32, initial: i64) {
        self.globals[index as usize].initial = initial;
    }

    pub fn export_function(&mut self, name: &str, index: u32) {
        self.exports.push(Export {
            name: String::from(name),
            kind: EXPORT_FUNCTION,
            index,
        });
    }

    pub fn export_memory(&mut self, name: &str) {
        self.exports.push(Export {
            name: String::from(name),
            kind: EXPORT_MEMORY,
            index: 0,
        });
    }

    pub fn export_global(&mut self, name: &str, index: u32) {
        self.exports.push(Export {
            name: String::from(name),
            kind: EXPORT_GLOBAL,
            index,
        });
    }

    pub fn set_elements(&mut self, functions: Vec<u32>) {
        self.elements = functions;
    }

    pub fn add_data(&mut self, offset: u32, bytes: Vec<u8>) {
        self.data.push(Data { offset, bytes });
    }

    pub fn finish(&self, imported: u32) -> Vec<u8> {
        let mut out = Vec::new();
        out.extend_from_slice(&[0x00, 0x61, 0x73, 0x6d, 0x01, 0x00, 0x00, 0x00]);

        let mut body = Vec::new();
        leb::put_u32(&mut body, self.types.len() as u32);
        for ty in self.types.iter() {
            body.push(0x60);
            put_types(&mut body, &ty.params);
            put_types(&mut body, &ty.results);
        }
        leb::put_section(&mut out, SECTION_TYPE, &body);

        if !self.imports.is_empty() || self.is_shared {
            body.clear();
            let shared = if self.is_shared { 1 } else { 0 };
            leb::put_u32(&mut body, self.imports.len() as u32 + shared);
            for import in self.imports.iter() {
                leb::put_name(&mut body, import.module.as_str());
                leb::put_name(&mut body, import.name.as_str());
                body.push(0x00);
                leb::put_u32(&mut body, import.type_index);
            }
            if self.is_shared {
                leb::put_name(&mut body, "env");
                leb::put_name(&mut body, "memory");
                body.push(0x02);
                body.push(0x03);
                leb::put_u32(&mut body, 1);
                leb::put_u32(&mut body, self.memory_max_pages);
            }
            leb::put_section(&mut out, SECTION_IMPORT, &body);
        }

        body.clear();
        leb::put_u32(&mut body, self.functions.len() as u32);
        for function in self.functions.iter() {
            leb::put_u32(&mut body, function.type_index);
        }
        leb::put_section(&mut out, SECTION_FUNCTION, &body);

        body.clear();
        leb::put_u32(&mut body, 1);
        body.push(0x70);
        body.push(0x00);
        leb::put_u32(&mut body, self.elements.len() as u32 + 1);
        leb::put_section(&mut out, SECTION_TABLE, &body);

        if !self.is_shared {
            body.clear();
            leb::put_u32(&mut body, 1);
            body.push(0x01);
            leb::put_u32(&mut body, self.memory_pages);
            leb::put_u32(&mut body, self.memory_max_pages);
            leb::put_section(&mut out, SECTION_MEMORY, &body);
        }

        if !self.globals.is_empty() {
            body.clear();
            leb::put_u32(&mut body, self.globals.len() as u32);
            for global in self.globals.iter() {
                body.push(global.ty.byte());
                body.push(if global.is_mutable { 0x01 } else { 0x00 });
                match global.ty {
                    ValType::I64 => {
                        body.push(op::I64_CONST);
                        leb::put_s64(&mut body, global.initial);
                    }
                    _ => {
                        body.push(op::I32_CONST);
                        leb::put_s32(&mut body, global.initial as i32);
                    }
                }
                body.push(op::END);
            }
            leb::put_section(&mut out, SECTION_GLOBAL, &body);
        }

        body.clear();
        leb::put_u32(&mut body, self.exports.len() as u32);
        for export in self.exports.iter() {
            leb::put_name(&mut body, export.name.as_str());
            body.push(export.kind);
            let index = if export.kind == EXPORT_FUNCTION {
                export.index + imported
            } else {
                export.index
            };
            leb::put_u32(&mut body, index);
        }
        leb::put_section(&mut out, SECTION_EXPORT, &body);

        if !self.elements.is_empty() {
            body.clear();
            leb::put_u32(&mut body, 1);
            leb::put_u32(&mut body, 0);
            body.push(op::I32_CONST);
            leb::put_s32(&mut body, 1);
            body.push(op::END);
            leb::put_u32(&mut body, self.elements.len() as u32);
            for function in self.elements.iter() {
                leb::put_u32(&mut body, *function + imported);
            }
            leb::put_section(&mut out, SECTION_ELEMENT, &body);
        }

        if self.is_shared {
            body.clear();
            leb::put_u32(&mut body, self.data.len() as u32);
            leb::put_section(&mut out, SECTION_DATA_COUNT, &body);
        }

        body.clear();
        leb::put_u32(&mut body, self.functions.len() as u32);
        for function in self.functions.iter() {
            let mut entry = Vec::new();
            put_locals(&mut entry, &function.locals);
            if function.is_defined {
                entry.extend_from_slice(&function.code.bytes);
            } else {
                entry.push(op::UNREACHABLE);
            }
            entry.push(op::END);
            leb::put_bytes(&mut body, &entry);
        }
        leb::put_section(&mut out, SECTION_CODE, &body);

        if !self.data.is_empty() {
            body.clear();
            leb::put_u32(&mut body, self.data.len() as u32);
            for data in self.data.iter() {
                if self.is_shared {
                    leb::put_u32(&mut body, 1);
                } else {
                    leb::put_u32(&mut body, 0);
                    body.push(op::I32_CONST);
                    leb::put_s32(&mut body, data.offset as i32);
                    body.push(op::END);
                }
                leb::put_bytes(&mut body, &data.bytes);
            }
            leb::put_section(&mut out, SECTION_DATA, &body);
        }

        body.clear();
        leb::put_name(&mut body, "name");
        let mut names = Vec::new();
        leb::put_u32(&mut names, (self.imports.len() + self.functions.len()) as u32);
        let mut index = 0;
        for import in self.imports.iter() {
            leb::put_u32(&mut names, index);
            leb::put_name(&mut names, import.name.as_str());
            index += 1;
        }
        for function in self.functions.iter() {
            leb::put_u32(&mut names, index);
            leb::put_name(&mut names, function.name.as_str());
            index += 1;
        }
        body.push(0x01);
        leb::put_bytes(&mut body, &names);
        leb::put_section(&mut out, SECTION_CUSTOM, &body);

        out
    }
}

fn put_types(out: &mut Vec<u8>, types: &[ValType]) {
    leb::put_u32(out, types.len() as u32);
    for ty in types.iter() {
        out.push(ty.byte());
    }
}

fn put_locals(out: &mut Vec<u8>, locals: &[ValType]) {
    let mut runs: Vec<(u32, ValType)> = Vec::new();
    for ty in locals.iter() {
        let count = runs.len();
        if count > 0 && runs[count - 1].1 == *ty {
            runs[count - 1].0 += 1;
        } else {
            runs.push((1, *ty));
        }
    }
    leb::put_u32(out, runs.len() as u32);
    for run in runs.iter() {
        leb::put_u32(out, run.0);
        out.push(run.1.byte());
    }
}
