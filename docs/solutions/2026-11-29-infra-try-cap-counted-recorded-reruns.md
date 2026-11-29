# Infra try cap counted a point's recorded re-runs

**Symptom.** Seed-0 pilot point r1-24 was re-run after a setup fix (Amendment 4). The re-run hit the 90-minute
first-try Slurm limit (`job_timeout`) and was left as an infrastructure failure, instead of being re-run at the full
330-minute limit.

**Cause.** `_run_evals` re-ran infra failures while `e.attempts < MAX_INFRA_TRIES`. `attempts` is the lifetime count.
That count included the point's 3 earlier recorded runs (kept in `history` by `rerun_points`), so a re-run after a fix
already had no tries left.

**Fix (abf58c0).** The cap now counts the tries made in the current call (`attempts - first + 1`). `die explore-retry
NAME --keys ...` (`retry_infra`) continues a point that ran out of tries, at 330 minutes for a timeout, without
moving the attempt to `history`. r1-24 was then admitted after a 118-minute flow.

**Also seen.** In the seed-100 pilot, 6 of the 8 first-try timeouts ran on one node (rye-02). Their re-runs took
2 to 54 minutes. A first-try timeout says nothing about the point.
