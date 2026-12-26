pub fn put_u32(out: &mut Vec<u8>, value: u32) {
    put_u64(out, value as u64);
}

pub fn put_u64(out: &mut Vec<u8>, value: u64) {
    let mut rest = value;
    loop {
        let low = (rest & 0x7f) as u8;
        rest >>= 7;
        if rest == 0 {
            out.push(low);
            return;
        }
        out.push(low | 0x80);
    }
}

pub fn put_s32(out: &mut Vec<u8>, value: i32) {
    put_s64(out, value as i64);
}

pub fn put_s64(out: &mut Vec<u8>, value: i64) {
    let mut rest = value;
    loop {
        let low = (rest & 0x7f) as u8;
        rest >>= 7;
        let is_done = (rest == 0 && low & 0x40 == 0) || (rest == -1 && low & 0x40 != 0);
        if is_done {
            out.push(low);
            return;
        }
        out.push(low | 0x80);
    }
}

pub fn put_name(out: &mut Vec<u8>, name: &str) {
    put_bytes(out, name.as_bytes());
}

pub fn put_bytes(out: &mut Vec<u8>, bytes: &[u8]) {
    put_u32(out, bytes.len() as u32);
    out.extend_from_slice(bytes);
}

pub fn put_section(out: &mut Vec<u8>, id: u8, body: &[u8]) {
    out.push(id);
    put_bytes(out, body);
}
