# EvidenceRetractionReceipt

A standalone GenLayer Intelligent Contract for recording explicit corrections or
withdrawals of a previously pinned publication. A citation or evidence consumer
can inspect the latest assessment without destroying the original publication or
its historical receipts. There is no frontend, payment, reward or escrow module.

## Why consensus is useful

A changed page is not necessarily a retraction. The notice must identify the same
reference and actually withdraw or replace the baseline claim. Validators retrieve
the full pinned notice independently and assess every proposed classification,
quote, replacement and explanation. Inference and retrieval run inside the SDK
nondeterministic consensus block; deterministic state changes occur afterward.

Registration similarly retrieves the full baseline under exact consensus. Both
publication and notice must be UTF-8, HTTP 200, at most 16,000 raw bytes, and match
their SHA-256 pins. Oversize documents are rejected, never truncated into evidence.
Unavailable or changed notices yield inconclusive records, not assumed approval.

## Trust boundary

The registrant chooses the publication, subject, reference and content pins. The
notice URL must have exactly the same parsed requested hostname as the baseline.
This does NOT authenticate the publisher, prove ownership of a domain, establish
independent sources, attest the HTTP transport or redirects, or prove the original
claim true. Pinning a document does not make it trustworthy. A caller can create a
record for a publisher they control. Consumers must independently decide which
registrants and publishers to trust. There is no RocX, zkTLS or Internet Court
integration. The partnership news inspired the evidence-lifecycle use case only.

These are historical, explicitly submitted notice assessments, not continuous
monitoring or guarantees that no other retraction exists. A registered record is
`registered_unchecked`, never 'verified true'. Unrelated notices do not clear a
prior correction. Inconclusive checks retain prior decisions and set an uncertainty
flag. A withdrawn record cannot be reopened. New evidence after the monitoring
window needs a new registration; old records and receipts remain immutable.

## Methods

- `register(reference, subject, baseline_url, baseline_sha256, claim_quote,
  monitor_until)` returns a transaction-specific `err_...` ID. The complete baseline
  is retrieved, pinned and stored; reference and claim quote must occur in it.
- `assess_notice(record_id, notice_url, notice_sha256, expected_revision)` is owner
  only. It returns an immutable `ern_...` receipt. Revision checks reject stale
  submissions; there are at most 20 assessments within the 30-day maximum window.
- `close_record(record_id)` lets the owner stop early or anyone close after expiry.
  Closing does not erase, reverse or invent a classification. No deposits can lock.
- `get_record`, `get_receipt`, `list_records(offset, limit)` and
  `list_receipts(offset, limit)` provide exact readback and paginated discovery.

Composite commitments use sorted-key, ASCII-escaped JSON with no extra whitespace
and SHA-256. Registration binds network, contract, owner, timestamp and sequence.
Receipts bind the complete baseline, config hash, previous receipt, notice URL and
pin, all assessment fields, revision and network time. IDs are derived from their
canonical bodies. They are not guessed from a global 'latest' value.

## Reproducible demonstration

`examples/original.txt`, `examples/correction.txt` and `examples/withdrawal.txt`
are deliberately fictional fixtures, not real manufacturer evidence. Serve them
from the same HTTPS hostname at a fixed commit, calculate the raw-byte SHA-256 of
each file, and use Studio Normal (Full Consensus) mode. This deployment uses
**Studio Next / Studio Devnet, chain 61997**, not the main Studio chain 61999.
The main Studio was rate-limited during deployment and did not list validators.

1. Register `REF-17`, subject `Example sensor / test fixture`, the original URL,
   its digest, claim `The Example sensor has a verified range of 500 metres.`,
   and a future Unix `monitor_until` (at least 60 seconds, at most 30 days).
2. Obtain the returned ID from that finalized successful transaction and read
   its record. Confirm baseline, owner, hash, `registered_unchecked`, revision 0.
3. Call `assess_notice` with the correction URL and digest, expected_revision 0.
   Wait for finalized successful execution, then read that exact returned receipt.
   Expected classification: corrected; replacement: `Correct range: 50 metres.`
4. Optionally assess the withdrawal with expected_revision 1. Verify withdrawn
   status and both original receipts still readable. Reuse must fail.

No private keys are needed in this repository. Studio signing stays in the user's
browser. `deployments/deployment.json` records the actual instance and successful
deployment. The complete live workflow is recorded separately when verified; do
not infer completion merely from the instructions above.

Deployed contract: [Studio Next Explorer](https://explorer-studio-next.genlayer.com/address/0x9fC42a452323AbA54dEBEd80EB58b080c04096C1).
Source commit: `56eb1e9deb751bc8b2b75b32aa6a29f985452893`.
Full source compared after CRLF-to-LF and trailing-whitespace normalization:
14,281 characters, SHA-256 `209806fc64681aead3c4bad7c993825bdc7f53d9ac5ee377f783682dc3fa7f7d`.

## Tests

```sh
python -m pip install -r requirements-test.txt
GENVM_VERSION=v0.6.0-rc19 python -m pytest tests -q
```

Official `gltest.direct` runs the actual submitted contract, not a separate model.
HTTP and LLM responses are mocked. These tests cannot establish live consensus or
model accuracy; the deployment workflow must be checked independently. Run Direct
Mode on Linux: its loader currently unlinks an open temporary file, which fails on
Windows. This project uses GitHub Actions for that environment, not WSL or a patched
test framework. See the public workflow for actual results.

Tests cover commitments, full bodies, source changes and missing evidence,
unsupported model classifications/quotes/replacements, validator disagreement,
URL authorities, same-host constraints, authorization, replay, expiry recovery,
retry history, concurrent registration IDs, pagination and closure serialization.

Public run [48344057360](https://github.com/klopp78/evidenceretractionreceipt-genlayer/actions/runs/48344057360)
passed all **45 official Direct Mode tests**. Local Python syntax compilation
also passed. This is not a claim that the full GenVM semantic linter ran.

Read-only verification, once `deployments/manifest.json` records the completed run:

```sh
npm ci --ignore-scripts --omit=dev
npm run verify
```

The verifier reads deployed source, historical records, complete commitments,
transaction-specific returns, inputs, senders, zero attached transfer value and
successful finalized consensus. It sends no transaction and uses no signing key.
