# Gate model

## Inputs

A scan is a function of three inputs: the tracked files of the commit, the configuration
(`.pqc-check.toml`, rule packs, baseline) and the as-of date.

- **Files.** In a Git work tree pqc-check lists files with `git ls-files`, so untracked
  and ignored files never influence the result. Binary files (a NUL byte in the first
  8 KiB) and files above `max_file_size` are skipped.
- **As-of date.** `--as-of`, else `PQC_CHECK_AS_OF`, else the HEAD commit date
  (`git log -1 --format=%cs`). Re-running an old commit therefore gives the old result,
  and a deadline becomes overdue with the first commit after it, not at midnight on an
  idle branch. Without Git the fallback is today's date, flagged as non-deterministic.

## Fingerprints

Each finding has a fingerprint: the first 32 hex characters of
`sha256("v1", rule id, path, whitespace-normalised line text, occurrence index)`. It is
stable when the line moves or is re-indented and changes when the line itself, the file
path or the rule changes. Identical lines in one file are told apart by occurrence index.
SARIF carries it as `partialFingerprints["pqcCheck/v1"]`, GitLab Code Quality as
`fingerprint`.

## Baseline

`pqc-check baseline` writes `.pqc-check/baseline.json` (sorted, two-space indented, one
entry per fingerprint). New entries get the deadline configured for their rule's phase in
`[baseline] phase_deadlines`; existing entries keep their deadline and note, so tightening
the configuration does not silently extend accepted findings. Edit the file to set an
individual deadline or a note. `--prune` removes entries whose finding is gone.

Running `pqc-check baseline` accepts every current finding, so the baseline file is the
place where risk is accepted. Review changes to it like code and protect it with
`CODEOWNERS` or an equivalent rule.

Rules marked `baselineable = false` are refused; they must be fixed or suppressed inline
with a reason.

## Statuses

For each finding, in this order:

1. inline ignore with a reason → `suppressed`
2. rule not baselineable → `not-baselineable` (blocks)
3. in the baseline, deadline before as-of → `overdue` (blocks)
4. in the baseline → `baselined`
5. level at or above `fail_level` → `new` (blocks)
6. otherwise → `below-threshold`

A baseline entry without a matching finding is **stale**. Stale entries block by default
so the baseline only shrinks deliberately: when you fix a finding, prune it in the same
change. Set `fail_on_stale_baseline = false` to report them only.

## Levels and fail level

Rules have the level `error`, `warning` or `note`. The default `fail_level = "warning"`
blocks new errors and warnings. Notes (crypto-agility hints) are reported but never block
unless you lower the fail level to `note`.
