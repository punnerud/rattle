fn main() {
    rattle_build::Config::new().crate_("one_part", "rattle/src/lib.rt").deps(&["std"]).unproved().compile();
}
