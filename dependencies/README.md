# quiche dependency

Remora pins quiche 0.30.2 from crates.io. The root, traffic and fuzz lockfiles
record the same registry package and checksum. This release contains the fix
for [cloudflare/quiche#2835](https://github.com/cloudflare/quiche/issues/2835).
See [ADR 0016](../docs/adr/0016-quiche-minimum-payload.md) for the packet
generation invariant and the decision to retire the fork.

`quiche.json` records the release commit, crate checksum and file hashes.
The verifier checks all three lockfiles and the registry sources Cargo actually
resolves. The library test helper copies those verified sources, fixtures,
manifest and lockfile to a fresh directory. It runs the published test suite
with its own locked graph.

```sh
cargo fetch --locked
python3 scripts/validate/quiche_inputs.py
python3 scripts/validate/quiche_tests.py --output /tmp/quiche-tests-FRESH
```

When updating quiche, check the published archive checksum against the index
and regenerate the file hashes from that archive. Update all affected locks,
review the dependency and qlog schema changes, and rerun the affected build,
runtime and dependency checks. Prior qualification remains bound to its
recorded inputs and binary hashes.
