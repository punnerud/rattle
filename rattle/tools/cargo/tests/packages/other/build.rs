fn main() {
    rattle_build::Config::new().crate_("other_part", "rattle/src/lib.rt").deps(&["std"]).unproved().compile();
}
