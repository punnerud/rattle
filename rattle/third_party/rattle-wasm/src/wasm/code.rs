use crate::wasm::leb;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum ValType {
    I32,
    I64,
    F32,
    F64,
}

impl ValType {
    pub fn byte(self) -> u8 {
        match self {
            ValType::I32 => 0x7f,
            ValType::I64 => 0x7e,
            ValType::F32 => 0x7d,
            ValType::F64 => 0x7c,
        }
    }
}

pub const BLOCK_EMPTY: u8 = 0x40;

pub mod op {
    pub const UNREACHABLE: u8 = 0x00;
    pub const NOP: u8 = 0x01;
    pub const BLOCK: u8 = 0x02;
    pub const LOOP: u8 = 0x03;
    pub const IF: u8 = 0x04;
    pub const ELSE: u8 = 0x05;
    pub const END: u8 = 0x0b;
    pub const BR: u8 = 0x0c;
    pub const BR_IF: u8 = 0x0d;
    pub const BR_TABLE: u8 = 0x0e;
    pub const RETURN: u8 = 0x0f;
    pub const CALL: u8 = 0x10;
    pub const CALL_INDIRECT: u8 = 0x11;
    pub const DROP: u8 = 0x1a;
    pub const SELECT: u8 = 0x1b;
    pub const LOCAL_GET: u8 = 0x20;
    pub const LOCAL_SET: u8 = 0x21;
    pub const LOCAL_TEE: u8 = 0x22;
    pub const GLOBAL_GET: u8 = 0x23;
    pub const GLOBAL_SET: u8 = 0x24;

    pub const I32_LOAD: u8 = 0x28;
    pub const I64_LOAD: u8 = 0x29;
    pub const F32_LOAD: u8 = 0x2a;
    pub const F64_LOAD: u8 = 0x2b;
    pub const I32_LOAD8_S: u8 = 0x2c;
    pub const I32_LOAD8_U: u8 = 0x2d;
    pub const I32_LOAD16_S: u8 = 0x2e;
    pub const I32_LOAD16_U: u8 = 0x2f;
    pub const I64_LOAD8_S: u8 = 0x30;
    pub const I64_LOAD8_U: u8 = 0x31;
    pub const I64_LOAD16_S: u8 = 0x32;
    pub const I64_LOAD16_U: u8 = 0x33;
    pub const I64_LOAD32_S: u8 = 0x34;
    pub const I64_LOAD32_U: u8 = 0x35;
    pub const I32_STORE: u8 = 0x36;
    pub const I64_STORE: u8 = 0x37;
    pub const F32_STORE: u8 = 0x38;
    pub const F64_STORE: u8 = 0x39;
    pub const I32_STORE8: u8 = 0x3a;
    pub const I32_STORE16: u8 = 0x3b;
    pub const I64_STORE8: u8 = 0x3c;
    pub const I64_STORE16: u8 = 0x3d;
    pub const I64_STORE32: u8 = 0x3e;
    pub const MEMORY_SIZE: u8 = 0x3f;
    pub const MEMORY_GROW: u8 = 0x40;

    pub const I32_CONST: u8 = 0x41;
    pub const I64_CONST: u8 = 0x42;
    pub const F32_CONST: u8 = 0x43;
    pub const F64_CONST: u8 = 0x44;

    pub const I32_EQZ: u8 = 0x45;
    pub const I32_EQ: u8 = 0x46;
    pub const I32_NE: u8 = 0x47;
    pub const I32_LT_S: u8 = 0x48;
    pub const I32_LT_U: u8 = 0x49;
    pub const I32_GT_S: u8 = 0x4a;
    pub const I32_GT_U: u8 = 0x4b;
    pub const I32_LE_S: u8 = 0x4c;
    pub const I32_LE_U: u8 = 0x4d;
    pub const I32_GE_S: u8 = 0x4e;
    pub const I32_GE_U: u8 = 0x4f;

    pub const I64_EQZ: u8 = 0x50;
    pub const I64_EQ: u8 = 0x51;
    pub const I64_NE: u8 = 0x52;
    pub const I64_LT_S: u8 = 0x53;
    pub const I64_LT_U: u8 = 0x54;
    pub const I64_GT_S: u8 = 0x55;
    pub const I64_GT_U: u8 = 0x56;
    pub const I64_LE_S: u8 = 0x57;
    pub const I64_LE_U: u8 = 0x58;
    pub const I64_GE_S: u8 = 0x59;
    pub const I64_GE_U: u8 = 0x5a;

    pub const F32_EQ: u8 = 0x5b;
    pub const F32_NE: u8 = 0x5c;
    pub const F32_LT: u8 = 0x5d;
    pub const F32_GT: u8 = 0x5e;
    pub const F32_LE: u8 = 0x5f;
    pub const F32_GE: u8 = 0x60;
    pub const F64_EQ: u8 = 0x61;
    pub const F64_NE: u8 = 0x62;
    pub const F64_LT: u8 = 0x63;
    pub const F64_GT: u8 = 0x64;
    pub const F64_LE: u8 = 0x65;
    pub const F64_GE: u8 = 0x66;

    pub const I32_CLZ: u8 = 0x67;
    pub const I32_CTZ: u8 = 0x68;
    pub const I32_POPCNT: u8 = 0x69;
    pub const I32_ADD: u8 = 0x6a;
    pub const I32_SUB: u8 = 0x6b;
    pub const I32_MUL: u8 = 0x6c;
    pub const I32_DIV_S: u8 = 0x6d;
    pub const I32_DIV_U: u8 = 0x6e;
    pub const I32_REM_S: u8 = 0x6f;
    pub const I32_REM_U: u8 = 0x70;
    pub const I32_AND: u8 = 0x71;
    pub const I32_OR: u8 = 0x72;
    pub const I32_XOR: u8 = 0x73;
    pub const I32_SHL: u8 = 0x74;
    pub const I32_SHR_S: u8 = 0x75;
    pub const I32_SHR_U: u8 = 0x76;
    pub const I32_ROTL: u8 = 0x77;
    pub const I32_ROTR: u8 = 0x78;

    pub const I64_CLZ: u8 = 0x79;
    pub const I64_CTZ: u8 = 0x7a;
    pub const I64_POPCNT: u8 = 0x7b;
    pub const I64_ADD: u8 = 0x7c;
    pub const I64_SUB: u8 = 0x7d;
    pub const I64_MUL: u8 = 0x7e;
    pub const I64_DIV_S: u8 = 0x7f;
    pub const I64_DIV_U: u8 = 0x80;
    pub const I64_REM_S: u8 = 0x81;
    pub const I64_REM_U: u8 = 0x82;
    pub const I64_AND: u8 = 0x83;
    pub const I64_OR: u8 = 0x84;
    pub const I64_XOR: u8 = 0x85;
    pub const I64_SHL: u8 = 0x86;
    pub const I64_SHR_S: u8 = 0x87;
    pub const I64_SHR_U: u8 = 0x88;
    pub const I64_ROTL: u8 = 0x89;
    pub const I64_ROTR: u8 = 0x8a;

    pub const F32_ABS: u8 = 0x8b;
    pub const F32_NEG: u8 = 0x8c;
    pub const F32_CEIL: u8 = 0x8d;
    pub const F32_FLOOR: u8 = 0x8e;
    pub const F32_TRUNC: u8 = 0x8f;
    pub const F32_NEAREST: u8 = 0x90;
    pub const F32_SQRT: u8 = 0x91;
    pub const F32_ADD: u8 = 0x92;
    pub const F32_SUB: u8 = 0x93;
    pub const F32_MUL: u8 = 0x94;
    pub const F32_DIV: u8 = 0x95;
    pub const F32_MIN: u8 = 0x96;
    pub const F32_MAX: u8 = 0x97;
    pub const F32_COPYSIGN: u8 = 0x98;

    pub const F64_ABS: u8 = 0x99;
    pub const F64_NEG: u8 = 0x9a;
    pub const F64_CEIL: u8 = 0x9b;
    pub const F64_FLOOR: u8 = 0x9c;
    pub const F64_TRUNC: u8 = 0x9d;
    pub const F64_NEAREST: u8 = 0x9e;
    pub const F64_SQRT: u8 = 0x9f;
    pub const F64_ADD: u8 = 0xa0;
    pub const F64_SUB: u8 = 0xa1;
    pub const F64_MUL: u8 = 0xa2;
    pub const F64_DIV: u8 = 0xa3;
    pub const F64_MIN: u8 = 0xa4;
    pub const F64_MAX: u8 = 0xa5;
    pub const F64_COPYSIGN: u8 = 0xa6;

    pub const I32_WRAP_I64: u8 = 0xa7;
    pub const I32_TRUNC_F32_S: u8 = 0xa8;
    pub const I32_TRUNC_F32_U: u8 = 0xa9;
    pub const I32_TRUNC_F64_S: u8 = 0xaa;
    pub const I32_TRUNC_F64_U: u8 = 0xab;
    pub const I64_EXTEND_I32_S: u8 = 0xac;
    pub const I64_EXTEND_I32_U: u8 = 0xad;
    pub const I64_TRUNC_F32_S: u8 = 0xae;
    pub const I64_TRUNC_F32_U: u8 = 0xaf;
    pub const I64_TRUNC_F64_S: u8 = 0xb0;
    pub const I64_TRUNC_F64_U: u8 = 0xb1;
    pub const F32_CONVERT_I32_S: u8 = 0xb2;
    pub const F32_CONVERT_I32_U: u8 = 0xb3;
    pub const F32_CONVERT_I64_S: u8 = 0xb4;
    pub const F32_CONVERT_I64_U: u8 = 0xb5;
    pub const F32_DEMOTE_F64: u8 = 0xb6;
    pub const F64_CONVERT_I32_S: u8 = 0xb7;
    pub const F64_CONVERT_I32_U: u8 = 0xb8;
    pub const F64_CONVERT_I64_S: u8 = 0xb9;
    pub const F64_CONVERT_I64_U: u8 = 0xba;
    pub const F64_PROMOTE_F32: u8 = 0xbb;
    pub const I32_REINTERPRET_F32: u8 = 0xbc;
    pub const I64_REINTERPRET_F64: u8 = 0xbd;
    pub const F32_REINTERPRET_I32: u8 = 0xbe;
    pub const F64_REINTERPRET_I64: u8 = 0xbf;

    pub const I32_EXTEND8_S: u8 = 0xc0;
    pub const I32_EXTEND16_S: u8 = 0xc1;
    pub const I64_EXTEND8_S: u8 = 0xc2;
    pub const I64_EXTEND16_S: u8 = 0xc3;
    pub const I64_EXTEND32_S: u8 = 0xc4;

    pub const PREFIX_FC: u8 = 0xfc;
    pub const FC_I32_TRUNC_SAT_F32_S: u32 = 0;
    pub const FC_I32_TRUNC_SAT_F32_U: u32 = 1;
    pub const FC_I32_TRUNC_SAT_F64_S: u32 = 2;
    pub const FC_I32_TRUNC_SAT_F64_U: u32 = 3;
    pub const FC_I64_TRUNC_SAT_F32_S: u32 = 4;
    pub const FC_I64_TRUNC_SAT_F32_U: u32 = 5;
    pub const FC_I64_TRUNC_SAT_F64_S: u32 = 6;
    pub const FC_I64_TRUNC_SAT_F64_U: u32 = 7;
    pub const FC_MEMORY_INIT: u32 = 8;
    pub const FC_DATA_DROP: u32 = 9;
    pub const FC_MEMORY_COPY: u32 = 10;
    pub const FC_MEMORY_FILL: u32 = 11;

    pub const PREFIX_FE: u8 = 0xfe;
    pub const FE_NOTIFY: u32 = 0x00;
    pub const FE_WAIT32: u32 = 0x01;
    pub const FE_LOAD: u32 = 0x10;
    pub const FE_STORE: u32 = 0x17;
    pub const FE_ADD: u32 = 0x1e;
    pub const FE_SUB: u32 = 0x25;
    pub const FE_AND: u32 = 0x2c;
    pub const FE_OR: u32 = 0x33;
    pub const FE_XOR: u32 = 0x3a;
    pub const FE_EXCHANGE: u32 = 0x41;
    pub const FE_COMPARE_EXCHANGE: u32 = 0x48;
}

pub struct Code {
    pub bytes: Vec<u8>,
}

impl Code {
    pub fn new() -> Code {
        Code { bytes: Vec::new() }
    }

    pub fn len(&self) -> usize {
        self.bytes.len()
    }

    pub fn op(&mut self, opcode: u8) {
        self.bytes.push(opcode);
    }

    pub fn append(&mut self, other: &Code) {
        self.bytes.extend_from_slice(&other.bytes);
    }

    pub fn unreachable(&mut self) {
        self.op(op::UNREACHABLE);
    }

    pub fn block(&mut self) {
        self.op(op::BLOCK);
        self.op(BLOCK_EMPTY);
    }

    pub fn block_with(&mut self, result: ValType) {
        self.op(op::BLOCK);
        self.op(result.byte());
    }

    pub fn loop_(&mut self) {
        self.op(op::LOOP);
        self.op(BLOCK_EMPTY);
    }

    pub fn if_(&mut self) {
        self.op(op::IF);
        self.op(BLOCK_EMPTY);
    }

    pub fn if_with(&mut self, result: ValType) {
        self.op(op::IF);
        self.op(result.byte());
    }

    pub fn else_(&mut self) {
        self.op(op::ELSE);
    }

    pub fn end(&mut self) {
        self.op(op::END);
    }

    pub fn br(&mut self, depth: u32) {
        self.op(op::BR);
        leb::put_u32(&mut self.bytes, depth);
    }

    pub fn br_if(&mut self, depth: u32) {
        self.op(op::BR_IF);
        leb::put_u32(&mut self.bytes, depth);
    }

    pub fn br_table(&mut self, depths: &[u32], otherwise: u32) {
        self.op(op::BR_TABLE);
        leb::put_u32(&mut self.bytes, depths.len() as u32);
        for depth in depths.iter() {
            leb::put_u32(&mut self.bytes, *depth);
        }
        leb::put_u32(&mut self.bytes, otherwise);
    }

    pub fn return_(&mut self) {
        self.op(op::RETURN);
    }

    pub fn call(&mut self, function: u32) {
        self.op(op::CALL);
        leb::put_u32(&mut self.bytes, function);
    }

    pub fn call_indirect(&mut self, type_index: u32) {
        self.op(op::CALL_INDIRECT);
        leb::put_u32(&mut self.bytes, type_index);
        self.op(0x00);
    }

    pub fn drop_(&mut self) {
        self.op(op::DROP);
    }

    pub fn select(&mut self) {
        self.op(op::SELECT);
    }

    pub fn local_get(&mut self, local: u32) {
        self.op(op::LOCAL_GET);
        leb::put_u32(&mut self.bytes, local);
    }

    pub fn local_set(&mut self, local: u32) {
        self.op(op::LOCAL_SET);
        leb::put_u32(&mut self.bytes, local);
    }

    pub fn local_tee(&mut self, local: u32) {
        self.op(op::LOCAL_TEE);
        leb::put_u32(&mut self.bytes, local);
    }

    pub fn global_get(&mut self, global: u32) {
        self.op(op::GLOBAL_GET);
        leb::put_u32(&mut self.bytes, global);
    }

    pub fn global_set(&mut self, global: u32) {
        self.op(op::GLOBAL_SET);
        leb::put_u32(&mut self.bytes, global);
    }

    pub fn i32_const(&mut self, value: i32) {
        self.op(op::I32_CONST);
        leb::put_s32(&mut self.bytes, value);
    }

    pub fn i64_const(&mut self, value: i64) {
        self.op(op::I64_CONST);
        leb::put_s64(&mut self.bytes, value);
    }

    pub fn f32_const_bits(&mut self, bits: u32) {
        self.op(op::F32_CONST);
        self.bytes.extend_from_slice(&bits.to_le_bytes());
    }

    pub fn f64_const_bits(&mut self, bits: u64) {
        self.op(op::F64_CONST);
        self.bytes.extend_from_slice(&bits.to_le_bytes());
    }

    pub fn memory(&mut self, opcode: u8, offset: u32) {
        self.op(opcode);
        self.op(0x00);
        leb::put_u32(&mut self.bytes, offset);
    }

    pub fn memory_size(&mut self) {
        self.op(op::MEMORY_SIZE);
        self.op(0x00);
    }

    pub fn memory_grow(&mut self) {
        self.op(op::MEMORY_GROW);
        self.op(0x00);
    }

    pub fn fc(&mut self, sub: u32) {
        self.op(op::PREFIX_FC);
        leb::put_u32(&mut self.bytes, sub);
    }

    pub fn memory_copy(&mut self) {
        self.fc(op::FC_MEMORY_COPY);
        self.op(0x00);
        self.op(0x00);
    }

    pub fn memory_fill(&mut self) {
        self.fc(op::FC_MEMORY_FILL);
        self.op(0x00);
    }

    pub fn memory_init(&mut self, segment: u32) {
        self.fc(op::FC_MEMORY_INIT);
        leb::put_u32(&mut self.bytes, segment);
        self.op(0x00);
    }

    pub fn data_drop(&mut self, segment: u32) {
        self.fc(op::FC_DATA_DROP);
        leb::put_u32(&mut self.bytes, segment);
    }

    pub fn atomic(&mut self, sub: u32, align: u8) {
        self.op(op::PREFIX_FE);
        leb::put_u32(&mut self.bytes, sub);
        self.op(align);
        self.op(0x00);
    }
}
