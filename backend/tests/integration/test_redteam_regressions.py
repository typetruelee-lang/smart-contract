"""레드팀 점검에서 재현된 공격의 회귀 테스트."""
import io
import threading

import httpx
import pytest
from pypdf import PdfReader, PdfWriter

from app.core.db import SessionLocal
from app.models import AnchorJob
from app.services import anchoring, pdf_engine
from tests.conftest import complete_contract, create_text_contract, sign, signature_png
from tests.integration.test_ots_anchoring import ots_net  # noqa: F401  (fixture)
from tests.unit.test_ots import API


def _joined_contract(client_factory):
    a, b = client_factory(), client_factory()
    a.login("hong")
    b.login("kim")
    cid, fields = create_text_contract(a)
    by = {f["label"]: f for f in fields}
    vals = {by["대여금액"]["field_id"]: "1000000", by["채권자"]["field_id"]: "홍길동", by["채무자"]["field_id"]: "김철수",
            by["상환일"]["field_id"]: "2027-01-31", by["이자율"]["field_id"]: "3"}
    assert a.put(f"/api/contracts/{cid}/values", {"values": vals}).status_code == 200
    token = a.post(f"/api/contracts/{cid}/invite").json()["invite_token"]
    assert b.post(f"/api/invites/{token}/accept").status_code == 200
    return a, b, cid, by


def test_changed_terms_never_carry_counterparty_signature(client_factory):
    """B 서명 후 A 가 금액을 바꾸면, 새 버전·미리보기 PDF 어디에도 B 의 서명이 남지 않는다 (위조 계약서 방지)."""
    a, b, cid, by = _joined_contract(client_factory)
    sign(b, cid)
    assert a.put(f"/api/contracts/{cid}/values", {"values": {by["대여금액"]["field_id"]: "100000000"}}).json()["version_no"] == 2
    view = a.get(f"/api/contracts/{cid}").json()
    assert all(f["value"] is None for f in view["payload"]["fields"] if f["type"] == "SIGNATURE")
    assert "sig_meta" not in view["payload"]
    pdf = a.get(f"/api/contracts/{cid}/pdf/preview").content
    r = PdfReader(io.BytesIO(pdf))
    assert sum(len(p.images) for p in r.pages) == 0
    text = "\n".join(p.extract_text() or "" for p in r.pages).replace(" ", "")
    assert "미리보기" in text and "계약완료시각" not in text


def test_preview_marks_itself_even_with_valid_signatures(client_factory):
    a, b, cid, _ = _joined_contract(client_factory)
    sign(b, cid)  # 같은 버전에 대한 유효한 서명은 보이되, 미리보기임을 분명히 표시
    pdf = a.get(f"/api/contracts/{cid}/pdf/preview").content
    r = PdfReader(io.BytesIO(pdf))
    assert sum(len(p.images) for p in r.pages) == 1
    assert "미리보기" in r.pages[0].extract_text().replace(" ", "")


def test_concurrent_signing_always_completes(client_factory):
    """두 당사자가 동시에 서명해도 계약이 완료되고 두 서명이 모두 남는다 (전에는 '둘 다 서명했는데 미완료'로 멈춤)."""
    for _ in range(4):
        a, b, cid, _ = _joined_contract(client_factory)
        starts = {}
        for who, cl in (("a", a), ("b", b)):
            view = cl.get(f"/api/contracts/{cid}").json()
            s = cl.post(f"/api/contracts/{cid}/identity/start").json()
            cl.post(f"/api/contracts/{cid}/identity/complete", {"session_id": s["session_id"]})
            cl.post(f"/api/contracts/{cid}/review", {"version_no": view["current_version_no"], "content_checked": True, "own_will": True,
                                                     "e_signature_consent": True, "retention_acknowledged": True})
            starts[who] = cl.post(f"/api/contracts/{cid}/sign/start").json()
        codes = {}

        def go(who, cl):
            st = starts[who]
            codes[who] = cl.post(f"/api/contracts/{cid}/sign/complete",
                                 {"request_id": st["request_id"], "version_no": st["version_no"], "signature_image": signature_png()}).status_code

        ts = [threading.Thread(target=go, args=("a", a)), threading.Thread(target=go, args=("b", b))]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert codes == {"a": 200, "b": 200}
        view = a.get(f"/api/contracts/{cid}").json()
        assert view["status"] == "COMPLETED"
        assert all(f["value"] for f in view["payload"]["fields"] if f["type"] == "SIGNATURE" and f["required"])
        assert a.get(f"/api/contracts/{cid}/events").json()["chain_valid"] is True


def _blank_pdf(side: float) -> bytes:
    w = PdfWriter()
    w.add_blank_page(width=side, height=side)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def test_giant_page_pdf_rejected_before_rendering():
    """수백 바이트짜리 거대한 쪽 PDF 로 OCR 렌더링 메모리를 수 GB 쓰게 하는 공격 차단."""
    data = _blank_pdf(14400)
    assert len(data) < 1000
    with pytest.raises(pdf_engine.UploadError):
        pdf_engine.validate_pdf_upload(data, "a.pdf", "application/pdf")
    pdf_engine.validate_pdf_upload(_blank_pdf(842), "a.pdf", "application/pdf")  # A4 는 통과


def test_giant_page_upload_api_returns_422(client_factory):
    a = client_factory()
    a.login("hong")
    r = a.c.post("/api/uploads/pdf/analyze", files={"file": ("big.pdf", _blank_pdf(14400), "application/pdf")}, headers=a._h())
    assert r.status_code == 422


def test_ots_confirm_lookup_error_does_not_fail_paid_record(client_factory, ots_net, monkeypatch):  # noqa: F811
    """제출 후 여러 번 확인한 뒤 블록 탐색기가 잠깐 오류를 내도 기록이 영구 실패가 되지 않는다."""
    monkeypatch.setenv("ANCHOR_MAX_ATTEMPTS", "2")
    from app.core import config
    config.get_settings.cache_clear()
    a, _, cid = complete_contract(client_factory)
    co = a.post(f"/api/contracts/{cid}/anchor/checkout").json()
    assert a.post(f"/api/contracts/{cid}/anchor/confirm", {"payment_id": co["payment_id"], "result": "success"}).json()["anchor_status"] == "SUBMITTED"
    for _ in range(4):  # 아직 블록 미포함 상태로 여러 번 확인
        with SessionLocal() as db:
            anchoring.run_due_jobs(db, force=True)
    ots_net.mined = True
    real = ots_net.handler

    def explorer_down(req: httpx.Request) -> httpx.Response:
        return httpx.Response(503) if str(req.url).startswith(API) else real(req)

    ots_net.handler = explorer_down
    with SessionLocal() as db:
        anchoring.run_due_jobs(db, force=True)
        job = db.query(AnchorJob).filter_by(contract_id=cid).one()
        assert job.status == "SUBMITTED" and job.last_error
    ots_net.handler = real
    with SessionLocal() as db:
        anchoring.run_due_jobs(db, force=True)
    assert a.get(f"/api/contracts/{cid}/anchor").json()["anchor"]["status"] == "CONFIRMED"


def test_user_retry_cannot_force_external_calls(client_factory, ots_net):  # noqa: F811
    a, _, cid = complete_contract(client_factory)
    co = a.post(f"/api/contracts/{cid}/anchor/checkout").json()
    a.post(f"/api/contracts/{cid}/anchor/confirm", {"payment_id": co["payment_id"], "result": "success"})
    before = len(ots_net.calls)
    for _ in range(5):
        assert a.post(f"/api/contracts/{cid}/anchor/retry").status_code == 200
    assert len(ots_net.calls) == before  # 다음 확인 예정 시각 전에는 외부 호출 없음
