// SPDX-License-Identifier: Apache-2.0
use boundary::kit;

#[test]
fn large_data() {
    assert_eq!(unsafe { kit::large_data() }, 42);
}
