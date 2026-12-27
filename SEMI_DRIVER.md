# Dokodemo-door method: force-through entrance assumption (semi-ciphertext driver)

Named 2026-12-28. Like a door placed before the other side has one:
assume the provider opening entrance exists, carry the residual,
fall back when refused, ride the entrance automatically when it ships.

A small driver pattern for API keys, measured 2026-12-28.

## Problem

An agent interface should not carry a plaintext API key. Ambiguous key
shapes make guessing dangerous: in 10,000 synthetic keys with overlapping
shapes (ambiguity rate 49.2%), plaintext guessing leaked the key to the
wrong provider 24.5% of the time. Envelope encryption leaked 0, at
1.49 sends on average.

## Semi-ciphertext operator

Readable columns (shape class, host, generation, verification type) travel
next to a sealed body. Only the provider boundary can open it. The store
holds ciphertext, columns, and a residual record. No plaintext at rest.

## Force-through entrance assumption

No current provider exposes that opening entrance. Instead of stopping,
the driver assumes the entrance exists and carries the residual as
columns: `s_dagger=assumed`, `residual=1.0`, `verification=hypothetical`.

1. Lazy thunk: nothing is sent or opened until demand forces it.
2. Try the semi-ciphertext first.
3. On refusal, fall back to device-side opening plus Bearer over TLS.
4. Record `certified` or `assumed-failed-fallback` in the ledger.
5. Identical inputs are memoized by fingerprint and never re-sent.

If a provider ships the entrance, the same driver rides it automatically
and the residual closes from 1.0 to 0 by generation append, preserving
the assumption history.

## Measured

- Local two-server test: entrance server succeeds with 0 plaintext
  presentations; no-entrance server succeeds via fallback, cost is
  1 extra round trip. Memoization makes re-sends 0. Stored record
  contains 0 plaintext.
- Real workflow ledger: demand rate 82.4%, repeat rate 25%, giving
  38% fewer sends with lazy evaluation plus memoization.
- Force overhead median 1.22 microseconds.

## Cost, honestly

Without a provider entrance, fallback still opens the key inside the
user device for a moment. The driver cannot do content-dependent work
(error translation, cache display). Certificate verification stays on
the device. The cryptography in `semi_driver.py` is a prototype form;
production use should use standard AEAD constructions.

## Files

- `semi_driver.py` — reference implementation (4,307 bytes).
- Browser app store: AES-GCM ciphertext with a non-extractable device
  master key, residual visible via the `/semi` command.

License: MIT OR Apache-2.0, same as this repository.
