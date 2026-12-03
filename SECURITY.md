# Security policy

## Reporting a vulnerability

Report vulnerabilities in pqc-check privately through GitHub's
[private vulnerability reporting](https://github.com/t11z/pqc-check/security/advisories/new).
Please do not open a public issue. You can expect an acknowledgement within a week.

In scope:

- code execution, path traversal or file writes outside the requested output paths when
  scanning an untrusted repository or loading its configuration and rule packs;
- denial of service through crafted input (for example catastrophic regex backtracking
  in a built-in rule);
- a built-in rule that systematically misses the vulnerability it claims to detect.

A missed or spurious finding in a single case is a normal bug: open an issue.

## Trust model

pqc-check reads the repository it scans, including `.pqc-check.toml` and the rule packs
it names. Rule packs contain regular expressions, which run in Python's `re` engine; a
hostile pack can make a scan slow but cannot execute code. pqc-check runs `git` with
`safe.directory=*` to list files and read the HEAD commit date. It makes no network
connections.

## Supported versions

Only the latest release receives fixes.
