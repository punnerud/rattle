use crate::compiler::Compiler;
use mir::{BinaryOp, BulkOp, IntTy, Intrinsic, Rvalue, Statement, Ty, UnaryOp, VectorOp, WideOp};

fn kind_of(ty: Ty) -> &'static str {
    match ty {
        Ty::Int(IntTy::U128) | Ty::Int(IntTy::I128) => "128-bit",
        Ty::Float(_) | Ty::MaybeNan(_) => "float",
        Ty::Term(_) => "vector or other",
        _ => "integer",
    }
}

fn unary_name(operator: UnaryOp) -> &'static str {
    match operator {
        UnaryOp::Neg => "Neg",
        UnaryOp::Not => "Not",
        UnaryOp::Abs(_) => "Abs",
        UnaryOp::LeadingZeros => "LeadingZeros",
        UnaryOp::TrailingZeros => "TrailingZeros",
        UnaryOp::CountOnes => "CountOnes",
        UnaryOp::SwapBytes => "SwapBytes",
        UnaryOp::ReverseBits => "ReverseBits",
        UnaryOp::IsNan => "IsNan",
        UnaryOp::Canonical => "Canonical",
        UnaryOp::Sqrt(_) => "Sqrt",
        UnaryOp::ToWhole(_, _) => "ToWhole",
    }
}

fn binary_name(operator: BinaryOp) -> &'static str {
    match operator {
        BinaryOp::Add(_) => "Add",
        BinaryOp::Sub(_) => "Sub",
        BinaryOp::Mul(_) => "Mul",
        BinaryOp::Div(_) => "Div",
        BinaryOp::Rem(_) => "Rem",
        BinaryOp::Min(_) => "Min",
        BinaryOp::Max(_) => "Max",
        BinaryOp::Minimum(_) => "Minimum",
        BinaryOp::Maximum(_) => "Maximum",
        BinaryOp::CopySign => "CopySign",
        BinaryOp::BitAnd => "BitAnd",
        BinaryOp::BitOr => "BitOr",
        BinaryOp::BitXor => "BitXor",
        BinaryOp::BitNand => "BitNand",
        BinaryOp::Shl(_) => "Shl",
        BinaryOp::Shr(_) => "Shr",
        BinaryOp::RotateLeft => "RotateLeft",
        BinaryOp::RotateRight => "RotateRight",
        BinaryOp::BitDeposit => "BitDeposit",
        BinaryOp::BitExtract => "BitExtract",
        BinaryOp::CarrylessMul => "CarrylessMul",
        BinaryOp::Eq => "Eq",
        BinaryOp::Ne => "Ne",
        BinaryOp::Lt => "Lt",
        BinaryOp::Le => "Le",
        BinaryOp::Gt => "Gt",
        BinaryOp::Ge => "Ge",
        BinaryOp::ThreeWay => "ThreeWay",
    }
}

fn wide_name(operator: WideOp) -> &'static str {
    match operator {
        WideOp::OverflowingAdd => "Wide OverflowingAdd",
        WideOp::OverflowingSub => "Wide OverflowingSub",
        WideOp::OverflowingMul => "Wide OverflowingMul",
        WideOp::WideningMul => "Wide WideningMul",
        WideOp::WideningCarrylessMul => "Wide WideningCarrylessMul",
    }
}

fn intrinsic_name(intrinsic: &Intrinsic<'_>) -> &'static str {
    match intrinsic {
        Intrinsic::Wide(operator, _) => wide_name(*operator),
        Intrinsic::FunnelShl => "FunnelShl",
        Intrinsic::FunnelShr => "FunnelShr",
        Intrinsic::Select(_) => "Select",
        Intrinsic::Repeat(_) => "Repeat",
        Intrinsic::BlackBox(_) => "BlackBox",
        Intrinsic::Transmute(_, _) => "Transmute",
        Intrinsic::Prefetch => "Prefetch",
        Intrinsic::SpinLoop => "SpinLoop",
        Intrinsic::Offset => "Offset",
        Intrinsic::Distance => "Distance",
        Intrinsic::Addr => "Addr",
        Intrinsic::WithAddr => "WithAddr",
        Intrinsic::ExposeProvenance => "ExposeProvenance",
        Intrinsic::WithExposedProvenance => "WithExposedProvenance",
        Intrinsic::MapPages => "MapPages",
        Intrinsic::UnmapPages => "UnmapPages",
        Intrinsic::AtomicLoad(_, _) => "AtomicLoad",
        Intrinsic::AtomicStore(_, _) => "AtomicStore",
        Intrinsic::Swap(_, _) => "Swap",
        Intrinsic::CompareExchange(_, _) => "CompareExchange",
        Intrinsic::Fetch(_, _, _) => "Fetch",
        Intrinsic::Fence => "Fence",
        Intrinsic::Spawn => "Spawn",
        Intrinsic::Wait => "Wait",
        Intrinsic::Wake => "Wake",
        Intrinsic::SystemCall(_) => "SystemCall",
        Intrinsic::RemapPages => "RemapPages",
    }
}

fn vector_name(operation: &VectorOp<'_>) -> &'static str {
    match operation {
        VectorOp::EachLane(_) => "EachLane",
        VectorOp::AllOnesIf(_) => "AllOnesIf",
        VectorOp::LaneIndices => "LaneIndices",
        VectorOp::Select(_, _, _) => "Select",
        VectorOp::Fold(_, _, _) => "Fold",
        VectorOp::GetLane(_, _) => "GetLane",
        VectorOp::SetLane(_, _, _) => "SetLane",
        VectorOp::Shuffle(_, _, _) => "Shuffle",
        VectorOp::ShuffleBy(_, _, _) => "ShuffleBy",
        VectorOp::Swizzle(_, _, _) => "Swizzle",
        VectorOp::ToBools(_) => "ToBools",
        VectorOp::ToBitmask(_) => "ToBitmask",
        VectorOp::FromArray(_) => "FromArray",
        VectorOp::ToArray(_) => "ToArray",
        VectorOp::Reinterpret(_) => "Reinterpret",
        VectorOp::MaskedLoad(_, _, _) => "MaskedLoad",
        VectorOp::Gather(_, _, _) => "Gather",
        VectorOp::MaskedStore(_, _, _) => "MaskedStore",
        VectorOp::Scatter(_, _, _) => "Scatter",
        VectorOp::Sha256Rounds(_, _) => "Sha256Rounds",
        VectorOp::Sha256Schedule(_) => "Sha256Schedule",
    }
}

fn bulk_name(operation: BulkOp) -> &'static str {
    match operation {
        BulkOp::CopyBytes => "CopyBytes",
        BulkOp::CopyNonoverlapping => "CopyNonoverlapping",
        BulkOp::FillBytes => "FillBytes",
        BulkOp::CompareBytes => "CompareBytes",
    }
}

impl<'p> Compiler<'p> {
    fn count(&mut self, group: &str, name: &str, detail: &str) {
        let mut key = String::from(group);
        key.push(' ');
        key.push_str(name);
        if !detail.is_empty() {
            key.push_str(", ");
            key.push_str(detail);
        }
        let seen = match self.census.get(&key) {
            Some(count) => *count,
            None => 0,
        };
        self.census.insert(key, seen + 1);
    }

    pub fn count_statement(&mut self, statement: &Statement<'_>) {
        match statement {
            Statement::Assign(_, _) => {}
            Statement::Store(_, _) => self.count("statement", "Store", ""),
            Statement::Vector(_, operation) => self.count("vector", vector_name(operation), ""),
            Statement::Bulk(_, operation, _) => self.count("bulk", bulk_name(*operation), ""),
            Statement::Call(_, _, _) => self.count("statement", "Call", ""),
            Statement::ReadConstant(_, _, _, _) => self.count("statement", "ReadConstant", ""),
            Statement::WithStorage(_, _, _) => self.count("statement", "WithStorage", ""),
            Statement::WithWitness(_, _, _, _, _) => self.count("statement", "WithWitness", ""),
            Statement::Cond(_, _, _) => self.count("statement", "Cond", ""),
            Statement::Switch(_, _, _) => self.count("statement", "Switch", ""),
            Statement::Block(_) => self.count("statement", "Block", ""),
            Statement::Loop(_) => self.count("statement", "Loop", ""),
            Statement::Exit(_) => self.count("statement", "Exit", ""),
            Statement::Return(_) => self.count("statement", "Return", ""),
            Statement::Label(_) => self.count("statement", "Label", ""),
            Statement::Abort(_) => self.count("statement", "Abort", ""),
            Statement::Unreachable => self.count("statement", "Unreachable", ""),
        }
    }

    pub fn count_rvalue(&mut self, rvalue: &Rvalue<'_>) {
        match rvalue {
            Rvalue::Operand(_) => self.count("rvalue", "Operand", ""),
            Rvalue::Unary(operator, ty, _) => self.count("unary", unary_name(*operator), kind_of(*ty)),
            Rvalue::Binary(operator, ty, _, _) => self.count("binary", binary_name(*operator), kind_of(*ty)),
            Rvalue::MulAdd(_, _, _, _, _) => self.count("rvalue", "MulAdd", ""),
            Rvalue::Cast(from, to, _) => self.count("rvalue", "Cast", cast_kind(*from, *to)),
            Rvalue::TruncatingCast(from, to, _) => self.count("rvalue", "TruncatingCast", cast_kind(*from, *to)),
            Rvalue::SaturatingCast(from, to, _) => self.count("rvalue", "SaturatingCast", cast_kind(*from, *to)),
            Rvalue::BitCast(_, _, _) => self.count("rvalue", "BitCast", ""),
            Rvalue::RoundingCast(_, from, to, _) => self.count("rvalue", "RoundingCast", cast_kind(*from, *to)),
            Rvalue::ChooseBits(_, _) => self.count("rvalue", "ChooseBits", ""),
            Rvalue::Construct(_, _, _) => self.count("rvalue", "Construct", ""),
            Rvalue::Extract(_, _, _) => self.count("rvalue", "Extract", ""),
            Rvalue::VariantOf(_) => self.count("rvalue", "VariantOf", ""),
            Rvalue::Load(_) => self.count("rvalue", "Load", ""),
            Rvalue::AddressOf(_) => self.count("rvalue", "AddressOf", ""),
            Rvalue::VariantAt(_) => self.count("rvalue", "VariantAt", ""),
            Rvalue::SizeOf(_) => self.count("rvalue", "SizeOf", ""),
            Rvalue::AlignOf(_) => self.count("rvalue", "AlignOf", ""),
            Rvalue::SizeFrom(_) => self.count("rvalue", "SizeFrom", ""),
            Rvalue::AlignFrom(_) => self.count("rvalue", "AlignFrom", ""),
            Rvalue::ConstValue(_) => self.count("rvalue", "ConstValue", ""),
            Rvalue::IsSame(_, _) => self.count("rvalue", "IsSame", ""),
            Rvalue::FunctionPointer(_) => self.count("rvalue", "FunctionPointer", ""),
            Rvalue::CFunctionPointer(_) => self.count("rvalue", "CFunctionPointer", ""),
            Rvalue::TablePointer(_) => self.count("rvalue", "TablePointer", ""),
            Rvalue::StaticPointer(_) => self.count("rvalue", "StaticPointer", ""),
            Rvalue::ThreadLocalPointer(_) => self.count("rvalue", "ThreadLocalPointer", ""),
            Rvalue::Intrinsic(intrinsic, _) => self.count("intrinsic", intrinsic_name(intrinsic), ""),
        }
    }
}

fn cast_kind(from: Ty, to: Ty) -> &'static str {
    match (kind_of(from), kind_of(to)) {
        ("float", "float") => "float to float",
        ("float", "128-bit") => "float to 128-bit",
        ("float", _) => "float to integer",
        ("128-bit", "float") => "128-bit to float",
        (_, "float") => "integer to float",
        ("128-bit", _) | (_, "128-bit") => "with 128-bit",
        _ => "integer to integer",
    }
}
