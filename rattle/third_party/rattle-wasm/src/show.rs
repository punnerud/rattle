use mir::{Body, Entry, Function, Statement};

pub fn function(name: &str, function: &Function<'_>) -> String {
    let mut out = String::new();
    out.push_str(name);
    out.push_str("\n");
    line(1, format!("parameters {:?}", function.parameters), &mut out);
    line(1, format!("result {:?}", function.result), &mut out);
    line(1, format!("variables {:?}", function.variables), &mut out);
    match &function.entry {
        Entry::Start => {}
        Entry::Resume(place, local, labels) => {
            line(1, format!("resume {:?} into {} with {} labels", place, local, labels), &mut out);
        }
    }
    body(&function.body, 1, &mut out);
    out
}

fn line(depth: usize, text: String, out: &mut String) {
    let mut level = 0;
    while level < depth {
        out.push_str("  ");
        level += 1;
    }
    out.push_str(text.as_str());
    out.push_str("\n");
}

fn body(statements: &Body<'_>, depth: usize, out: &mut String) {
    for statement in statements.clone() {
        match &statement {
            Statement::Cond(test, on_true, on_false) => {
                line(depth, format!("Cond {:?}", test), out);
                body(on_true, depth + 1, out);
                if !on_false.is_empty() {
                    line(depth, String::from("else"), out);
                    body(on_false, depth + 1, out);
                }
            }
            Statement::Switch(source, arms, otherwise) => {
                line(depth, format!("Switch {:?}", source), out);
                for arm in arms.clone() {
                    line(depth, format!("arm {:?}", arm.keys), out);
                    body(&arm.body, depth + 1, out);
                }
                line(depth, String::from("otherwise"), out);
                body(otherwise, depth + 1, out);
            }
            Statement::Block(inner) => {
                line(depth, String::from("Block"), out);
                body(inner, depth + 1, out);
            }
            Statement::Loop(inner) => {
                line(depth, String::from("Loop"), out);
                body(inner, depth + 1, out);
            }
            Statement::WithStorage(local, ty, inner) => {
                line(depth, format!("WithStorage {} {:?}", local, ty), out);
                body(inner, depth + 1, out);
            }
            Statement::WithWitness(table, trait_id, terms, variables, inner) => {
                line(
                    depth,
                    format!("WithWitness {:?} {:?} {:?} {:?}", table, trait_id, terms, variables),
                    out,
                );
                body(inner, depth + 1, out);
            }
            _ => line(depth, format!("{:?}", statement), out),
        }
    }
}
