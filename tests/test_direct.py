"""Official Direct Mode runs the submitted contract; web and model hosts are mocked."""
from pathlib import Path
import datetime
import hashlib
import json
import re
import pytest
from gltest.direct import VMContext, deploy_contract

ROOT = Path(__file__).resolve().parents[1]
A, B = ["0x" + c * 40 for c in "12"]
BASE = 1796774400
URL = "https://publisher.example/original.txt"
NOTICE_URL = "https://publisher.example/correction.txt"
CLAIM = "The Example sensor has a verified range of 500 metres."
ORIGINAL = "Example publisher technical bulletin REF-17. " + CLAIM
CORRECTION = "Correction for REF-17: The Example sensor range was overstated. Correct range: 50 metres."
WITHDRAWAL = "Retraction for REF-17: We withdraw our entire 500 metre sensor range claim."


def canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha(x):
    return hashlib.sha256(x.encode()).hexdigest()


def clock(vm, stamp):
    import genlayer as gl
    value = datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc).isoformat()
    vm.warp(value)
    gl.message.datetime = value


@pytest.fixture
def env():
    vm = VMContext()
    with vm.activate():
        c = deploy_contract(ROOT / "contracts/evidence_retraction_receipt.py", vm)
        from genlayer import Address
        vm.sender = Address(A)
        clock(vm, BASE)
        yield vm, c


def web(vm, baseline=ORIGINAL, notice=CORRECTION, status=200):
    vm.clear_mocks()
    vm.mock_web(re.escape(URL), {"status": 200, "body": baseline})
    vm.mock_web(re.escape(NOTICE_URL), {"status": status, "body": notice})


def register(vm, c, **changes):
    web(vm)
    args = dict(reference="REF-17", subject="Example sensor / test fixture", baseline_url=URL,
                baseline_sha256=sha(ORIGINAL), claim_quote=CLAIM, monitor_until=BASE + 3600)
    args.update(changes)
    return c.register(**args)


def answer(kind="corrected"):
    return {"classification": kind,
            "reference_quote": "REF-17" if kind in ("withdrawn", "corrected") else "",
            "notice_quote": "The Example sensor range was overstated." if kind == "corrected" else "We withdraw our entire 500 metre sensor range claim." if kind == "withdrawn" else "",
            "replacement": "Correct range: 50 metres." if kind == "corrected" else "",
            "reason": "The notice explicitly identifies the reference and addresses its original range claim."}


def mock(vm, raw=None, notice=CORRECTION, supported=True, status=200):
    web(vm, notice=notice, status=status)
    vm.mock_llm("RETRACTION_ASSESS", json.dumps(json.dumps(answer() if raw is None else raw)))
    vm.mock_llm("RETRACTION_VALIDATE", json.dumps(json.dumps({"supported": supported})))


def assess(c, rid, notice=CORRECTION, revision=0):
    return c.assess_notice(rid, NOTICE_URL, sha(notice), revision)


def test_full_correction_all_hashes_and_readback(env):
    vm, c = env
    rid = register(vm, c)
    assert vm.run_validator() is True
    initial = json.loads(c.get_record(rid))
    assert rid == "err_" + sha(canon(initial["config"]))
    assert initial["baseline"]["body"] == ORIGINAL
    mock(vm)
    receipt_id = assess(c, rid)
    assert vm.run_validator() is True
    receipt = json.loads(c.get_receipt(receipt_id))
    assert receipt_id == "ern_" + sha(canon(receipt))
    context, observed = receipt["context"], receipt["assessment"]
    assert observed["context_hash"] == sha(canon(context))
    assert observed["notice"]["sha256"] == sha(observed["notice"]["body"])
    assert context["config_hash"] == sha(canon(initial["config"]))
    assert context["baseline"] == initial["baseline"]
    record = json.loads(c.get_record(rid))
    assert record["latest_receipt"] == receipt_id and record["status"] == "corrected"
    assert record["revision"] == 1 and not record["has_uncertain_check"]
    assert c.get_version() == "evidence-retraction.v1"


def test_terminal_withdrawal_blocks_replay(env):
    vm, c = env
    rid = register(vm, c)
    mock(vm, answer("withdrawn"), WITHDRAWAL)
    assess(c, rid, WITHDRAWAL)
    assert vm.run_validator() is True
    assert json.loads(c.get_record(rid))["status"] == "withdrawn"
    with pytest.raises(Exception, match="closed_or_expired"):
        assess(c, rid, WITHDRAWAL, 1)


def test_unauthorized_cannot_publish_notice_or_close(env):
    vm, c = env
    rid = register(vm, c)
    from genlayer import Address
    with vm.prank(Address(B)):
        with pytest.raises(Exception, match="owner_only"):
            assess(c, rid)
        with pytest.raises(Exception, match="owner_or_expiry"):
            c.close_record(rid)


def test_retry_preserves_baseline_and_receipt_chain(env):
    vm, c = env
    rid = register(vm, c)
    mock(vm, answer("inconclusive"))
    first = assess(c, rid)
    first_body = c.get_receipt(first)
    assert vm.run_validator() is True
    mock(vm)
    second = assess(c, rid, revision=1)
    assert vm.run_validator() is True
    assert first != second and c.get_receipt(first) == first_body
    assert json.loads(c.get_receipt(second))["context"]["previous_receipt"] == first
    assert json.loads(c.get_record(rid))["baseline"]["body"] == ORIGINAL
    with pytest.raises(Exception, match="stale_revision"):
        assess(c, rid, revision=1)


def test_unrelated_never_restores_previously_corrected_claim(env):
    vm, c = env
    rid = register(vm, c)
    mock(vm)
    assess(c, rid)
    mock(vm, answer("unrelated"))
    assess(c, rid, revision=1)
    assert vm.run_validator() is True
    assert json.loads(c.get_record(rid))["status"] == "corrected"


def test_validator_rejects_changed_source_and_model_disagreement(env):
    vm, c = env
    rid = register(vm, c)
    mock(vm)
    assess(c, rid)
    mock(vm, notice=CORRECTION + " Different content.")
    assert vm.run_validator() is False
    mock(vm, supported=False)
    assert vm.run_validator() is False


@pytest.mark.parametrize("notice,status,expected", [(CORRECTION + " Changed", 200, "pin_mismatch"),
    (CORRECTION, 404, "http_error"), ("x" * 16001, 200, "size_rejected"), ("", 200, "size_rejected")])
def test_unavailable_or_incomplete_notice_is_inconclusive(env, notice, status, expected):
    vm, c = env
    rid = register(vm, c)
    mock(vm, notice=notice, status=status)
    rc = assess(c, rid)
    assert vm.run_validator() is True
    obs = json.loads(c.get_receipt(rc))["assessment"]
    assert obs["notice"]["state"] == expected
    assert obs["finding"]["classification"] == "inconclusive"
    assert json.loads(c.get_record(rid))["status"] == "registered_unchecked"
    assert json.loads(c.get_record(rid))["has_uncertain_check"] is True


@pytest.mark.parametrize("change", [{"classification": "approved"}, {"extra": "override"},
    {"reference_quote": "invented REF-17"}, {"notice_quote": "forged quotation"},
    {"replacement": ""}, {"replacement": "invented replacement"}, {"reason": ""},
    {"classification": "withdrawn"}, {"classification": "unrelated"}, {"classification": "inconclusive"}])
def test_malformed_or_inconsistent_inference_never_changes_claim_status(env, change):
    vm, c = env
    rid = register(vm, c)
    raw = answer()
    raw.update(change)
    mock(vm, raw)
    rc = assess(c, rid)
    assert vm.run_validator() is True
    assert json.loads(c.get_receipt(rc))["assessment"]["finding"]["classification"] == "inconclusive"


@pytest.mark.parametrize("bad", ["http://publisher.example/a", "https://u@publisher.example/a",
    "https://u:p@publisher.example/a", "https://publisher.example:443/a", "https://publisher.example/a#x",
    "https://publisher.example/a?x=y", "https://127.0.0.1/a", "https://localhost/a",
    "https://publisher.example\\@evil.example/a", "https://publisher.example/%2f/a",
    "https://publisher.example/../a", "https://Publisher.example/a", "https://evil..example/a"])
def test_reject_ambiguous_urls_before_retrieval(env, bad):
    vm, c = env
    with pytest.raises(Exception):
        register(vm, c, baseline_url=bad)


def test_sibling_host_notice_cannot_change_requested_publisher(env):
    vm, c = env
    rid = register(vm, c)
    for url in ("https://other.example/n", "https://sibling.publisher.example/n", "https://www.publisher.example/n"):
        with pytest.raises(Exception, match="same_requested_hostname"):
            c.assess_notice(rid, url, sha(CORRECTION), 0)


@pytest.mark.parametrize("change", [{"claim_quote": "Not in the source"}, {"reference": "REF-other"},
    {"baseline_sha256": "0" * 64}, {"baseline_sha256": "x" * 64},
    {"monitor_until": BASE + 59}, {"monitor_until": BASE + 2592001}, {"subject": ""}])
def test_invalid_baseline_or_window(env, change):
    vm, c = env
    with pytest.raises(Exception):
        register(vm, c, **change)


def test_expiry_and_permissionless_recovery_never_rewrite_status(env):
    vm, c = env
    rid = register(vm, c)
    clock(vm, BASE + 3600)
    with pytest.raises(Exception, match="closed_or_expired"):
        assess(c, rid)
    from genlayer import Address
    with vm.prank(Address(B)):
        assert c.close_record(rid) == rid
    rec = json.loads(c.get_record(rid))
    assert rec["closed"] and rec["status"] == "registered_unchecked"
    with pytest.raises(Exception, match="already_closed"):
        c.close_record(rid)


def test_concurrent_create_ids_and_paginated_specific_records(env):
    vm, c = env
    ids = [register(vm, c) for _ in range(3)]
    assert len(set(ids)) == 3
    assert json.loads(c.list_records(1, 1)) == ids[1:2]
    assert json.loads(c.list_records(99, 1)) == []
    receipts = []
    for rid in ids:
        mock(vm)
        receipts.append(assess(c, rid))
        assert json.loads(c.get_record(rid))["latest_receipt"] == receipts[-1]
    assert json.loads(c.list_receipts(1, 2)) == receipts[1:]
    with pytest.raises(Exception, match="invalid_page"):
        c.list_records(0, 0)
    with pytest.raises(Exception, match="invalid_page"):
        c.list_receipts(0, 51)


def test_network_time_required(env):
    vm, c = env
    import genlayer as gl
    gl.message.datetime = "2026-12-09T00:00:00"
    with pytest.raises(Exception, match="network_time_unavailable"):
        register(vm, c)


def test_closures_serialize_with_official_direct_mode(env):
    vm, c = env
    vm.check_pickling = True
    rid = register(vm, c)
    assert vm.run_validator() is True
    mock(vm)
    assess(c, rid)
    assert vm.run_validator() is True
