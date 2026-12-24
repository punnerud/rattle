# Startup memory with resolved pointers

**Not checked today:** this proof imports those of [M7-startup-prefix](../M7-startup-prefix/) and
[-live](../M7-startup-live/), which nothing checks, and M7-validate leaves this out when
clang's helper has another layout, as it has now.


Use a portable validator project generated for the same signed executable
and retain its proof directory and mounted dependencies.

```sh
ANTT=/path/to/antt python3 -B check.py /path/to/portable /path/to/p --mutations
```

The test checks the signature, compares both image and verdict hashes and
pages, and stages the object, layout, dyld, helper and proof modules in a
temporary project. The checker runs on one thread with its cache disabled.
`render()` returns the BoundWorld module for the native validator.

## Claims

* `bound-plan p f` replaces only the initial bytes with the rebased
  descriptors and the result of applying all modeled dyld writes.
  `ready-valid` proves each byte still fits even for arbitrary resolver values.
* `bound-world` transports the original startup conditions when `Lower p`
  holds. The argv table, non-null envp table and all source strings begin at
  or above the end of file-backed DATA. The proof preserves string lengths,
  terminating zeros, pointer vectors and the environment sentinel.
  `sample-bound` instantiates this for the nonempty startup sample and every
  resolver.
* `bound-pointers` and `bound-got` establish both descriptor words and the
  named GOT reads for the certified helper calls in the same memory after
  the TEXT overlay and DATA zero-fill. Exact GOT targets require each
  resolver result to fit in 64 bits.
* `kept-pointers` and `kept-got` permit any subsequent memory with the same
  bytes from the GOT segment base to the zero-fill boundary.
  `helper-kept` derives that preservation for a modeled helper transition
  and a matching output prefix. `post-bindings` packages both conclusions
  for any output unchanged below the settings address.

These are conditional properties of the supported Mach-O profile. The
resolver, initial inputs, external services and successful mappings remain
assumptions. No actual dyld or libSystem implementation is modeled here.
The negative claims in Reject.antt challenge input locations, the last
preserved byte, descriptor identity, import identity and the frame boundary.
