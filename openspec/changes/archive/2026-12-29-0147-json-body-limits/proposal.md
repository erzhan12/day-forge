# 0147 — wrong JSON never gives a 500

## Why

The audit of past bugs (#468) found that a wrong JSON value keeps turning into a 500, and that some bodies still do it today, on the login page without a session too. See [docs/features/0147_PLAN.md](../../../../docs/features/0147_PLAN.md).

## What Changes

- The shared parser answers 400 to integers outside 64 bits, lone surrogates and extreme nesting.
- The login page shows its usual error for the same bodies.
- A template `type` that is a list or an object gets the 400 the spec already asks for.
- A test sends wrong JSON to every write endpoint.

## Capabilities

- `platform/security`: MODIFIED shared JSON parser and login input rejection.

## Impact

Backend only. No migration, package or setting.
