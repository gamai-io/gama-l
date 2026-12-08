# `attest-run` — a CI step that leaves a receipt

A build that says "passed" is a claim with no evidence attached. This action runs the command and
writes a signed record of what actually ran: the argument digest, the exit code, the output digest and
the duration. The ledger is uploaded as an artifact and the head is printed in the job summary, so the
receipt can be checked later without trusting the CI UI.

```yaml
- uses: gamai-io/gama-l/.github/actions/attest-run@main
  with:
    command: pytest -q
    tool: tests
    ledger: .gama/ci.jsonl
    sign: "true"          # generate an Ed25519 key for this job
```

Outputs: `head` (sha256 of the last receipt) and `exit` (the command's own exit code). The step fails
with the command's exit code — a receipt is written even when the command fails, because a failed run
is the one you most want a record of.

## Checking it afterwards

```bash
gh run download <run-id> -n gama-l-attestation
gama-l receipt verify .gama/ci.jsonl
gama-l receipt audit .gama/ci.jsonl --anchor .gama/ci.jsonl.anchor.json
```

## What it proves, and what it does not

Proves: this command ran, in this job, with these arguments, and exited with this code; the receipt
has not been altered since. Does not prove: that the command did what its name suggests, that the
tests are good, or that nothing else ran outside the wrapper. A receipt is a record of a call, not a
verdict on the work.
