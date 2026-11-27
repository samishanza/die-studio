# CI sim check could never fail (2026-11-27)

**Symptom.** A new cocotb test (designs/cim16x4) failed (`FAIL=1` in the log) but the `sim` job was green.

**Cause.** The job ran `! grep -q '<failure' results.xml` under GitHub's default `bash -e`. Bash's errexit ignores a
command whose status is inverted with `!`, so the line could never stop the job. Every earlier sim check was
unenforced. Checked the run's log: all other designs (mac8, array4x4, ws4x4, ws8x8, ws16x16) did pass, so no earlier
result was wrong.

**Fix.** Explicit `if grep -q '<failure' ...; then exit 1; fi` (and the same for "no tests ran").

**Lesson.** Never rely on `!` under `set -e` for a check; test the check by making it fail once.
