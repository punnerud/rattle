use base::ItemId;
use layout::ItemMap;
use limits::CompilationConfig;
use mir::{Declaration, Function, PackedDeclaration, PackedFunction, Static};
use std::collections::HashMap;

pub struct NamedFunction {
    pub name: String,
    pub function: PackedFunction,
}

pub struct Program {
    functions: HashMap<ItemId, NamedFunction>,
    items: ItemMap,
    statics: Vec<PackedDeclaration>,
    static_positions: HashMap<ItemId, usize>,
    names: HashMap<ItemId, String>,
    /// The shim that each adapter of an `extern "Rust"` function calls. An adapter has no MIR.
    shims: HashMap<ItemId, String>,
}

impl Program {
    pub fn new(limits: CompilationConfig) -> Program {
        Program {
            functions: HashMap::new(),
            items: ItemMap::new(limits),
            statics: Vec::new(),
            static_positions: HashMap::new(),
            names: HashMap::new(),
            shims: HashMap::new(),
        }
    }

    pub fn add_function(&mut self, id: ItemId, name: &str, function: PackedFunction) {
        self.functions.insert(
            id,
            NamedFunction {
                name: String::from(name),
                function,
            },
        );
    }

    pub fn add_declaration(&mut self, id: ItemId, name: &str, declaration: PackedDeclaration) {
        let own = static_id(&declaration);
        match own {
            Some(static_id) => {
                self.names.insert(static_id, String::from(name));
                self.static_positions.insert(static_id, self.statics.len());
                self.statics.push(declaration);
            }
            None => {
                self.names.insert(id, String::from(name));
                self.items.insert(id, &declaration.get());
            }
        }
    }

    /// `adapter` is the name that upstream's `foreign::adapter_name` gives.
    pub fn add_shim(&mut self, adapter: &str, symbol: &str) {
        self.shims
            .insert(ItemId::root("extern").child(adapter), String::from(symbol));
    }

    pub fn shim(&self, id: ItemId) -> Option<String> {
        match self.shims.get(&id) {
            Some(symbol) => Some(symbol.clone()),
            None => None,
        }
    }

    pub fn items(&self) -> &ItemMap {
        &self.items
    }

    pub fn function(&self, id: ItemId) -> Option<Function<'_>> {
        match self.functions.get(&id) {
            Some(found) => Some(found.function.get()),
            None => None,
        }
    }

    pub fn function_name(&self, id: ItemId) -> String {
        match self.functions.get(&id) {
            Some(found) => found.name.clone(),
            None => format!("item#{:016x}", id.to_bits()),
        }
    }

    pub fn item_name(&self, id: ItemId) -> String {
        match self.names.get(&id) {
            Some(name) => name.clone(),
            None => format!("item#{:016x}", id.to_bits()),
        }
    }

    pub fn find_static(&self, id: ItemId) -> Option<Static<'_>> {
        let position = match self.static_positions.get(&id) {
            Some(position) => *position,
            None => return None,
        };
        match self.statics[position].get() {
            Declaration::Static(item) => Some(item),
            _ => None,
        }
    }
}

fn static_id(declaration: &PackedDeclaration) -> Option<ItemId> {
    match declaration.get() {
        Declaration::Static(item) => Some(item.id),
        _ => None,
    }
}
