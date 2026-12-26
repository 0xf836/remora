# ADR 0016: Preserve minimum QUIC payload after congestion-credit clamping

Status: adopted. Upstream quiche 0.30.2 supersedes the fork.

## Context

quiche 0.30.0 checked for minimum payload space before clamping the available
space to congestion credit. With only one to three bytes left after clamping,
it could emit a PING without room for mandatory padding. The peer could discard
the resulting packet, and the reported congestion loss could amplify into
application queue expiry. [RFC 9001 section 5.4.2](https://www.rfc-editor.org/rfc/rfc9001.html#section-5.4.2)
requires the header protection sample to fit inside the transmitted packet.

Once quiche has committed encrypted output, Remora cannot supply missing
plaintext padding through the public API. The project originally patched quiche
0.30.0 in [the fork](https://github.com/0xf836/quiche/commit/154ce1995f23efa434e72dac269f707145be2015).
Its guard deferred single PING packets when congestion credit was too low.
Its regression exercised one to three bytes of remaining credit across four
packet number lengths.

## Decision

Use the crates.io release of quiche 0.30.2 for Remora, traffic and fuzz.
[Upstream PR 2869](https://github.com/cloudflare/quiche/pull/2869) resolves
[issue 2835](https://github.com/cloudflare/quiche/issues/2835) and is included
in [release 0.30.2](https://github.com/cloudflare/quiche/releases/tag/0.30.2).
Upstream checks the four byte minimum after packing ACKs and clamping
congestion credit. When no frame has been packed and the payload would be too
short, it returns `Done` before consuming the pending PING. A packed ACK
satisfies the minimum on its own. The upstream regression checks that PING
waits until an ACK restores credit under CUBIC and BBR2.

## Consequences

The registry release removes the Git override and carries other upstream
stream, pacing and recovery changes. Its dependency requirements move optional
qlog to 0.18.3 and cap libc below 0.2.190. Configuration and the CONNECT-UDP
contract continue to use the same interfaces. Cargo pins the registry
checksum, and the [dependency verification tooling](../../dependencies/README.md)
checks the resolved source files and runs quiche's published library suite.
Existing benchmark and deployment evidence remains tied to its original
build inputs.
