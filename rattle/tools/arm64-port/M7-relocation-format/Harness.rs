// SPDX-License-Identifier: Apache-2.0
// Byte buffer adapters for extracted object and integer codecs.
#[derive(Default)]
struct Encoder(Vec<u8>);
impl Encoder {
    fn write_byte(&mut self, byte: u8) { self.0.push(byte); }
    fn write_raw(&mut self, bytes: &[u8]) { self.0.extend_from_slice(bytes); }
}
struct Decoder<'a>(&'a [u8]);
#[derive(Debug, PartialEq)]
enum DecodeErrorKind { InvalidValue, Short }
type DecodeError = DecodeErrorKind;
impl Decoder<'_> {
    fn error(&self, kind: DecodeErrorKind) -> DecodeError { kind }
    fn read_array<const N: usize>(&mut self) -> Result<[u8; N], DecodeError> {
        let prefix = self.0.get(..N).ok_or(DecodeErrorKind::Short)?;
        self.0 = &self.0[N..];
        Ok(prefix.try_into().unwrap())
    }
}
trait Encode: Sized {
    fn encode(&self, output: &mut Encoder);
    fn decode(input: &mut Decoder<'_>) -> Result<Self, DecodeError>;
}
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct ItemId(u64);
impl ItemId {
    fn to_bits(self) -> u64 { self.0 }
    fn from_bits(n: u64) -> Self { Self(n) }
}

// CODECS

fn check<T: Encode + Eq + std::fmt::Debug>(value: T, bytes: &[u8]) {
    let mut output = Encoder(vec![0xaa]);
    value.encode(&mut output);
    assert_eq!(output.0[0], 0xaa);
    assert_eq!(&output.0[1..], bytes);
    output.write_raw(&[0x5a, 0xa5]);
    let mut input = Decoder(&output.0[1..]);
    assert_eq!(T::decode(&mut input).unwrap(), value);
    assert_eq!(input.0, [0x5a, 0xa5]);
    for stop in 0..bytes.len() {
        assert_eq!(T::decode(&mut Decoder(&bytes[..stop])), Err(DecodeErrorKind::Short));
    }
}
fn main() {
    // CASES
    for tag in 17..=255 {
        assert_eq!(Field::decode(&mut Decoder(&[tag, 1, 2, 3, 4])), Err(DecodeErrorKind::InvalidValue));
    }
    check(Relocation::new(20, Field::Branch26, Symbol::Runtime(Runtime::Overflow)),
          &[20, 0, 0, 0, 8, 3, 1]);
    check(Relocation::new(32, Field::Branch26, Symbol::Function(ItemId(0x68a62f71cc98fb21))),
          &[32, 0, 0, 0, 8, 0, 33, 251, 152, 204, 113, 47, 166, 104]);
    println!("Field codec passed 17 tags, truncated prefixes, 239 unknown tags and two relocations");
}
