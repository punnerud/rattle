pub struct Image {
    pub base: u32,
    pub bytes: Vec<u8>,
}

impl Image {
    pub fn new(base: u32) -> Image {
        Image {
            base,
            bytes: Vec::new(),
        }
    }

    pub fn end(&self) -> u32 {
        self.base + self.bytes.len() as u32
    }

    pub fn alloc(&mut self, size: u64, align: u64) -> u32 {
        let align = if align == 0 { 1 } else { align as usize };
        let mut length = self.bytes.len();
        let absolute = self.base as usize + length;
        let padded = (absolute + align - 1) / align * align;
        length += padded - absolute;
        let start = length;
        length += size as usize;
        if length == start {
            length += 1;
        }
        self.bytes.resize(length, 0);
        self.base + start as u32
    }

    pub fn write(&mut self, address: u32, bytes: &[u8]) {
        let start = (address - self.base) as usize;
        let mut index = 0;
        while index < bytes.len() {
            self.bytes[start + index] = bytes[index];
            index += 1;
        }
    }

    pub fn write_u32(&mut self, address: u32, value: u32) {
        self.write(address, &value.to_le_bytes());
    }

    pub fn write_u64(&mut self, address: u32, value: u64) {
        self.write(address, &value.to_le_bytes());
    }

    pub fn write_number(&mut self, address: u32, size: u64, value: u128) {
        let bytes = value.to_le_bytes();
        let mut index = 0;
        while (index as u64) < size && index < 16 {
            self.write(address + index as u32, &[bytes[index]]);
            index += 1;
        }
    }
}
