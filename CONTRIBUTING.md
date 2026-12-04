# Contributing

Thanks for helping. Bug reports, false positives, false negatives and new rules are all
welcome. Open an issue first for larger changes.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e . pytest ruff
pytest
ruff check . && ruff format --check .
```

The engine uses the Python standard library only. Do not add runtime dependencies.
Tests use temporary Git repositories and never the network.

After changing rules, regenerate the rule reference:

```bash
pqc-check rules --format markdown > docs/rules.md
```

## Rule format

Built-in rules live in `src/pqc_check/rules/*.toml`; custom packs use the same format.

```toml
[[rule]]
id = "PQC-KEX-099"              # custom packs: any prefix except PQC-
title = "Short statement of the problem"
category = "kex"               # kex | secrets | primitive | iac | agility | hygiene
level = "error"                # error | warning | note
phase = 1                      # 0 hygiene, 1 key exchange/encryption, 2 signatures/inventory
baselineable = true            # false: can only be fixed or suppressed inline
files = ["**/*.conf"]          # globs: ** any depth, * within a segment
exclude = ["**/tests/**"]
once_per_file = false
message = "What is wrong and why it matters for post-quantum migration."
remediation = "What to do instead, concretely."
references = ["https://..."]

[rule.match]
type = "regex"                 # regex | cargo-feature | call-without
pattern = '''\bssl_ecdh_curve\b'''
flags = ["i"]                  # optional: case-insensitive
# multiline = true             # match across lines, report the first line
# if_file = '''...'''          # only files that contain this
# unless_file = '''...'''      # skip files that contain this
# unless_line = '''...'''      # skip matching lines that also contain this
# unless_block = '''...'''     # skip hits whose enclosing (), [] or {} group contains this

[[rule.examples]]
path = "nginx/site.conf"
content = '''
ssl_ecdh_curve prime256v1;
'''
expect = 1

[[rule.examples]]
path = "nginx/site.conf"
content = '''
ssl_ecdh_curve X25519MLKEM768:X25519;
'''
expect = 0
```

Matchers:

- `regex`: line by line (or across lines with `multiline`).
- `cargo-feature`: Cargo dependencies whose `features` contain a match for `features`;
  optional `crates` restricts the crate name, `include_dev` adds dev-dependencies.
- `call-without`: calls matching `call` whose argument list (balanced parentheses,
  string literals skipped) lacks `absent`.

## Requirements for new rules

1. **At least one positive and one negative example.** The test suite runs every example.
   The negative example should be the fixed form, not unrelated code.
2. **Synthetic examples only.** Never paste code or configuration from real projects or
   customers. Use documentation addresses (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24,
   2001:db8::/32) and `example.com`.
3. **A remediation that works today**, or that says honestly what is not available yet.
4. **Precision over recall.** A rule that fires on every file will be disabled. Gate on
   file type, context (`if_file`, `unless_line`, `unless_block`) or the fixed form (`unless_file`,
   or `unless_block` when the fix must sit in the same list rather than anywhere in the file).
5. **Facts with sources.** Claims about library defaults or standards go into
   `references`.

Fingerprints are part of users' committed baselines. Changing the line a rule reports or
splitting a rule invalidates baseline entries; call that out in the changelog.

## Pull requests

- Conventional Commits (`feat:`, `fix:`, `docs:` ...). The changelog follows Keep a
  Changelog.
- CI must pass: lint, tests on Linux/macOS/Windows, the self-scan and the docs check.
- By contributing you agree that your contribution is licensed under the MIT License.
