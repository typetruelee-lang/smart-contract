"""HTTP API."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.logging import mask_name
from app.core.security import clear_session, current_user, issue_session, issue_token
from app.models import User
from app.providers import get_ocr, get_toss_login
from app.providers.base import ProviderError, ProviderNotConfigured
from app.services import anchoring, catalog, evidence, pdf_engine, verification
from app.services import contracts as svc
from app.services.fields import FieldSpec, Suggestion, apply_suggestions, suggest_fields

router = APIRouter(prefix="/api")


def _pdf(data: bytes, filename: str) -> Response:
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{filename}"', "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


# ---------------- 인증 ----------------

class LoginIn(BaseModel):
    authorization_code: str = Field(min_length=1, max_length=512)
    referrer: str = Field(default="DEFAULT", pattern="^(DEFAULT|SANDBOX)$")


def _login(db: Session, response: Response, provider_name: str, user_key: str, name: str, token_mode: bool = False) -> dict:
    from sqlalchemy import select

    u = db.scalar(select(User).where(User.provider == provider_name, User.provider_user_key == user_key))
    if u is None:
        u = User(provider=provider_name, provider_user_key=user_key, display_name_masked=mask_name(name))
        db.add(u)
        db.commit()
    if token_mode:
        # 앱인토스 번들: 쿠키 대신 Bearer 토큰 (메모리에만 보관)
        return {"user": {"id": u.id, "name": u.display_name_masked}, "access_token": issue_token(u), "token_type": "Bearer"}
    csrf = issue_session(response, u)
    return {"user": {"id": u.id, "name": u.display_name_masked}, "csrf_token": csrf}


@router.post("/auth/toss/login")
def toss_login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    prov = get_toss_login()
    try:
        ident = prov.exchange(body.authorization_code, body.referrer)
    except ProviderError as e:
        raise HTTPException(401, detail={"code": "LOGIN_FAILED", "message": str(e)}) from e
    return _login(db, response, "toss" if prov.name == "production" else "toss-mock", ident.user_key, ident.name,
                  token_mode=request.headers.get("X-Auth-Mode") == "token")


class MockLoginIn(BaseModel):
    test_user: str = Field(pattern="^(hong|kim|lee|park)$")


@router.post("/auth/mock-login")
def mock_login(body: MockLoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """개발용 테스트 계정 로그인 (production 에서는 비활성화)."""
    if get_settings().is_production:
        raise HTTPException(404)
    from app.providers.toss import MockTossLoginProvider

    ident = MockTossLoginProvider().exchange(f"mock-code-{body.test_user}", "SANDBOX")
    return _login(db, response, "toss-mock", ident.user_key, ident.name, token_mode=request.headers.get("X-Auth-Mode") == "token")


@router.get("/auth/me")
def me(request: Request, user: User = Depends(current_user)):
    return {"user": {"id": user.id, "name": user.display_name_masked}, "csrf_token": request.cookies.get("kz_csrf")}


@router.post("/auth/logout")
def logout(response: Response):
    clear_session(response)
    return {"ok": True}


@router.delete("/auth/me")
def delete_me(response: Response, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """회원 탈퇴: 진행 중인 계약은 취소·원문 삭제, 로그인 식별자 삭제. 완료된 계약의 지문·진행 기록은 상대방 보호를 위해 유지."""
    from app.services import accounts
    r = accounts.withdraw(db, user, "user")
    clear_session(response)
    return {"ok": True, **r}


def _unlink_authorized(request: Request) -> bool:
    import base64
    import secrets as _secrets
    expected = get_settings().TOSS_UNLINK_BASIC_AUTH
    got = request.headers.get("Authorization", "")
    if not expected or not got.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(got[6:], validate=True).decode()
    except (ValueError, UnicodeDecodeError):
        return False
    return _secrets.compare_digest(decoded.encode(), expected.encode())


@router.api_route("/auth/toss/unlink", methods=["GET", "POST"])
async def toss_unlink_callback(request: Request, db: Session = Depends(get_db)):
    """토스 로그인 '연결 끊기' 콜백 (토스 서버 → 우리 서버, Basic 인증).
    사용자가 토스에서 연결을 끊거나 약관 동의를 철회·토스를 탈퇴하면 호출된다 → 해당 회원을 탈퇴 처리."""
    if not _unlink_authorized(request):
        raise HTTPException(401, detail={"code": "UNAUTHORIZED", "message": "인증 실패"})
    data: dict = dict(request.query_params)
    if request.method == "POST":
        try:
            body = await request.json()
            if isinstance(body, dict):
                data.update(body)
        except ValueError:
            form = await request.form()
            data.update({k: str(v) for k, v in form.items()})
    user_key = str(data.get("userKey") or data.get("user_key") or "").strip()
    referrer = str(data.get("referrer") or "UNLINK")[:32]
    if not user_key or len(user_key) > 128:
        raise HTTPException(422, detail={"code": "INVALID", "message": "userKey 가 없어요."})
    from app.services import accounts
    found = accounts.withdraw_by_toss_key(db, user_key, f"toss:{referrer}")
    return {"ok": True, "found": found}


# ---------------- 템플릿 / 빈칸 추천 ----------------

@router.get("/templates")
def templates():
    return {"templates": catalog.list_templates()}


@router.get("/templates/{tid}")
def template(tid: str):
    if tid not in catalog.TEMPLATES:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": "템플릿이 없어요."})
    return catalog.get_template(tid)


class SuggestIn(BaseModel):
    text: str = Field(max_length=svc.MAX_BODY)
    existing_labels: list[str] = Field(default_factory=list, max_length=200)


@router.post("/fields/suggest")
def fields_suggest(body: SuggestIn, user: User = Depends(current_user)):
    return {"suggestions": [s.model_dump() for s in suggest_fields(body.text, set(body.existing_labels))]}


class ApplyIn(BaseModel):
    text: str = Field(max_length=svc.MAX_BODY)
    suggestions: list[Suggestion] = Field(max_length=200)


@router.post("/fields/apply")
def fields_apply(body: ApplyIn, user: User = Depends(current_user)):
    try:
        text = apply_suggestions(body.text, body.suggestions)
    except ValueError as e:
        raise HTTPException(409, detail={"code": "STALE_SUGGESTION", "message": str(e)}) from e
    from app.services.fields import default_validation

    fields = [FieldSpec(label=s.label, type=s.type, required=s.required, assignee=s.assignee, options=s.options,
                        validation=default_validation(s.type)).model_dump() for s in body.suggestions]
    return {"text": text, "fields": fields}


# ---------------- PDF 업로드 (계약 생성 전 분석) ----------------

@router.post("/uploads/pdf/analyze")
async def analyze_pdf(file: UploadFile = File(...), user: User = Depends(current_user)):
    data = await file.read(get_settings().MAX_UPLOAD_MB * 1024 * 1024 + 1)
    try:
        pdf_engine.validate_pdf_upload(data, file.filename or "", file.content_type)
        ocr = None
        try:
            ocr = get_ocr()
        except ProviderNotConfigured:
            ocr = None
        res = pdf_engine.extract_pdf(data, ocr)
    except pdf_engine.UploadError as e:
        raise HTTPException(422, detail={"code": "INVALID_UPLOAD", "message": str(e)}) from e
    except ProviderNotConfigured as e:
        raise HTTPException(503, detail={"code": "OCR_UNAVAILABLE", "message": str(e)}) from e
    return {
        "pages": [{"width": p.width, "height": p.height, "ocr": p.ocr, "text": p.text} for p in res.pages],
        "text": res.text, "ocr_used": res.ocr_used,
        "suggestions": [s.model_dump() for s in suggest_fields(res.text)],
        "position_suggestions": res.position_suggestions,
    }


# ---------------- 계약 ----------------

class CreateIn(BaseModel):
    title: str = Field(max_length=100)
    contract_type: str = Field(default="general", max_length=32)
    source: str = Field(default="TEXT", pattern="^(TEXT|TEMPLATE)$")
    body_text: str = Field(default="", max_length=svc.MAX_BODY)
    fields: list[FieldSpec] = Field(default_factory=list, max_length=200)
    template_id: str | None = Field(default=None, max_length=40)


@router.post("/contracts")
def create_contract(body: CreateIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c = svc.create_contract(db, user, title=body.title, contract_type=body.contract_type, source=body.source,
                            body_text=body.body_text, fields=body.fields, template_id=body.template_id)
    return {"id": c.id}


@router.get("/clauses")
def list_clauses(contract_type: str = Query("general", max_length=32), template_id: str | None = Query(None, max_length=40)):
    from app.services import clauses
    return {"clauses": clauses.available(contract_type, template_id), "excluded": clauses.EXCLUDED,
            "max_custom": clauses.MAX_CUSTOM, "max_custom_len": clauses.MAX_CUSTOM_LEN}


class ClausesIn(BaseModel):
    library: list[str] = Field(default_factory=list, max_length=40)
    custom: list[str] = Field(default_factory=list, max_length=20)


@router.put("/contracts/{cid}/clauses")
def set_clauses(cid: str, body: ClausesIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, p = svc.get_contract_for(db, cid, user, lock=True)
    v = svc.set_clauses(db, c, p, body.library, [t[:1000] for t in body.custom])
    return {"version_no": v.version_no, "content_hash": v.content_hash}


@router.post("/contracts/upload")
async def create_from_pdf(file: UploadFile = File(...), title: str = Form(..., max_length=100), contract_type: str = Form("general"),
                          fields_json: str = Form("[]"), db: Session = Depends(get_db), user: User = Depends(current_user)):
    import json

    data = await file.read(get_settings().MAX_UPLOAD_MB * 1024 * 1024 + 1)
    try:
        pdf_engine.validate_pdf_upload(data, file.filename or "", file.content_type)
    except pdf_engine.UploadError as e:
        raise HTTPException(422, detail={"code": "INVALID_UPLOAD", "message": str(e)}) from e
    try:
        fields = [FieldSpec(**f) for f in json.loads(fields_json)]
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, detail={"code": "INVALID_FIELDS", "message": "빈칸 정보가 올바르지 않아요."}) from e
    c = svc.create_contract(db, user, title=title, contract_type=contract_type, source="PDF", body_text="", fields=fields, source_pdf=data)
    return {"id": c.id}


@router.get("/contracts")
def my_contracts(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return {"contracts": svc.list_my_contracts(db, user)}


@router.get("/contracts/{cid}")
def get_contract(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, p = svc.get_contract_for(db, cid, user)
    svc.record_view(db, c, p)
    return svc.contract_view(db, c, p)


class UpdateIn(BaseModel):
    title: str | None = Field(default=None, max_length=100)
    body_text: str | None = Field(default=None, max_length=svc.MAX_BODY)
    fields: list[FieldSpec] = Field(max_length=200)
    reason: str = Field(default="내용 수정", max_length=100)


@router.put("/contracts/{cid}/content")
def update_content(cid: str, body: UpdateIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, p = svc.get_contract_for(db, cid, user, lock=True)
    v = svc.update_content(db, c, p, title=body.title, body_text=body.body_text, fields=body.fields, reason=body.reason)
    return {"version_no": v.version_no, "content_hash": v.content_hash}


class ValuesIn(BaseModel):
    values: dict[str, Any] = Field(max_length=200)


@router.put("/contracts/{cid}/values")
def fill_values(cid: str, body: ValuesIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, p = svc.get_contract_for(db, cid, user, lock=True)
    v = svc.fill_values(db, c, p, body.values)
    return {"version_no": v.version_no, "content_hash": v.content_hash}


@router.post("/contracts/{cid}/ready")
def ready(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, p = svc.get_contract_for(db, cid, user, lock=True)
    svc.mark_ready(db, c, p)
    return {"status": c.status}


@router.post("/contracts/{cid}/invite")
def invite(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, p = svc.get_contract_for(db, cid, user, lock=True)
    return svc.invite(db, c, p)


@router.post("/contracts/{cid}/cancel")
def cancel(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, p = svc.get_contract_for(db, cid, user, lock=True)
    svc.cancel(db, c, p)
    return {"status": c.status}


@router.get("/invites/{token}")
def invite_preview(token: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return svc.invite_preview(db, token)


@router.post("/invites/{token}/accept")
def invite_accept(token: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c = svc.accept_invite(db, token, user)
    return {"contract_id": c.id}


class IdentityIn(BaseModel):
    session_id: str = Field(max_length=64)
    fail: bool = False


@router.post("/contracts/{cid}/identity/start")
def identity_start(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, p = svc.get_contract_for(db, cid, user)
    return svc.identity_start(db, c, p)


@router.post("/contracts/{cid}/identity/complete")
def identity_complete(cid: str, body: IdentityIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, p = svc.get_contract_for(db, cid, user, lock=True)
    svc.identity_complete(db, c, p, body.session_id, {"fail": body.fail})
    return {"identity_status": p.identity_status}


class ReviewIn(BaseModel):
    version_no: int
    content_checked: bool
    own_will: bool
    e_signature_consent: bool
    retention_acknowledged: bool = False


@router.post("/contracts/{cid}/review")
def review(cid: str, body: ReviewIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, p = svc.get_contract_for(db, cid, user, lock=True)
    svc.review(db, c, p, body.version_no, body.model_dump())
    return {"reviewed_version_no": p.reviewed_version_no}


@router.post("/contracts/{cid}/sign/start")
def sign_start(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, p = svc.get_contract_for(db, cid, user, lock=True)
    return svc.sign_start(db, c, p)


class SignIn(BaseModel):
    request_id: str = Field(max_length=64)
    version_no: int
    signature_image: str = Field(max_length=450_000)


@router.post("/contracts/{cid}/sign/complete")
def sign_complete(cid: str, body: SignIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, p = svc.get_contract_for(db, cid, user, lock=True)
    return svc.sign_complete(db, c, p, body.request_id, body.version_no, body.signature_image)


@router.get("/contracts/{cid}/versions/{a}/diff/{b}")
def diff(cid: str, a: int, b: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, _ = svc.get_contract_for(db, cid, user)
    return svc.version_diff(db, c, a, b)


@router.get("/contracts/{cid}/events")
def events(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, _ = svc.get_contract_for(db, cid, user)
    return {"events": [evidence.to_dict(e) for e in evidence.list_events(db, c.id)], "chain_valid": evidence.verify_chain(db, c.id)}


@router.get("/contracts/{cid}/pdf/contract")
def pdf_contract(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, _ = svc.get_contract_for(db, cid, user)
    return _pdf(*svc.contract_pdf(db, c))


@router.get("/contracts/{cid}/pdf/preview")
def pdf_preview(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, _ = svc.get_contract_for(db, cid, user)
    return _pdf(svc.preview_pdf(db, c), f"{c.contract_no}-preview.pdf")


@router.get("/contracts/{cid}/pdf/certificate")
def pdf_certificate(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, _ = svc.get_contract_for(db, cid, user)
    return _pdf(*svc.certificate_pdf(db, c, user.id))


@router.get("/contracts/{cid}/source.pdf")
def source_pdf(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, _ = svc.get_contract_for(db, cid, user)
    return Response(svc.source_pdf_bytes(db, c), media_type="application/pdf", headers={"Cache-Control": "no-store"})


@router.get("/contracts/{cid}/signatures/{sig}")
def signature(cid: str, sig: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, _ = svc.get_contract_for(db, cid, user)
    return Response(svc.signature_image(db, c, sig), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/contracts/{cid}/retention/extend")
def extend(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, p = svc.get_contract_for(db, cid, user, lock=True)
    svc.extend_retention(db, c, p)
    return {"purge_at": c.purge_at.isoformat() if c.purge_at else None}


# ---------------- 결제 / 블록체인 ----------------

@router.post("/contracts/{cid}/anchor/checkout")
def anchor_checkout(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, _ = svc.get_contract_for(db, cid, user)
    return anchoring.checkout(db, c, user)


class ConfirmIn(BaseModel):
    payment_id: str = Field(max_length=32)
    result: str = Field(default="success", pattern="^(success|fail|cancel)$")
    provider_payload: dict = Field(default_factory=dict)


@router.post("/contracts/{cid}/anchor/confirm")
def anchor_confirm(cid: str, body: ConfirmIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, _ = svc.get_contract_for(db, cid, user)
    return anchoring.confirm_payment(db, c, user, body.payment_id, {"result": body.result, **body.provider_payload})


@router.get("/contracts/{cid}/anchor")
def anchor_status(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, _ = svc.get_contract_for(db, cid, user)
    job = svc.latest_anchor(db, c)
    pay = svc.latest_payment(db, c)
    return {"anchor": svc.anchor_view(job), "payment": {"status": pay.status if pay else "NONE"}}


@router.post("/contracts/{cid}/anchor/retry")
def anchor_retry(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c, _ = svc.get_contract_for(db, cid, user)
    job = svc.latest_anchor(db, c)
    if job is None:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": "기록 요청이 없어요."})
    # 사용자가 외부 서비스(기록 서버·블록 탐색기) 호출을 마음대로 반복시키지 못하게, 예정 시각이 된 경우에만 처리
    due = job.next_attempt_at is None or job.next_attempt_at <= datetime.now(timezone.utc)
    if job.status in ("RETRY", "PENDING", "SUBMITTED") and due:
        job = anchoring.process_job(db, job.id)
    return {"anchor": svc.anchor_view(job)}


@router.get("/contracts/{cid}/anchor/proof")
def anchor_proof(cid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """OpenTimestamps 표준 증명 파일(.ots). 원본 PDF 와 함께 opentimestamps.org 에서 우리 서버 없이 검증할 수 있다."""
    c, _ = svc.get_contract_for(db, cid, user)
    job = svc.latest_anchor(db, c)
    if job is None or job.provider != "opentimestamps" or not job.anchored_value:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": "내려받을 기록 증명이 없어요."})
    from app.providers.ots import OpenTimestampsProvider
    data = OpenTimestampsProvider(db).proof_file(job.anchored_value)
    if data is None:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": "내려받을 기록 증명이 없어요."})
    return Response(content=data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{c.contract_no}.pdf.ots"'})


# ---------------- 공개 검증 ----------------

@router.get("/verify/{vid}")
def verify_lookup(vid: str, db: Session = Depends(get_db)):
    try:
        return verification.lookup(db, vid)
    except verification.VerifyError as e:
        raise HTTPException(e.status, detail={"code": "NOT_FOUND", "message": e.message}) from e


class CheckIn(BaseModel):
    document_hash: str = Field(max_length=80)
    verification_id: str | None = Field(default=None, max_length=24)


@router.post("/verify/check")
def verify_check(body: CheckIn, db: Session = Depends(get_db)):
    try:
        return verification.check(db, body.verification_id, body.document_hash)
    except verification.VerifyError as e:
        raise HTTPException(e.status, detail={"code": "VERIFY_ERROR", "message": e.message}) from e


@router.post("/verify/upload")
async def verify_upload(file: UploadFile = File(...), verification_id: str | None = Form(None), db: Session = Depends(get_db)):
    """서버측 검증 (파일은 저장하지 않고 Hash 만 계산)."""
    from app.services.hashing import sha256_bytes

    data = await file.read(get_settings().MAX_UPLOAD_MB * 1024 * 1024 + 1)
    try:
        pdf_engine.validate_pdf_upload(data, file.filename or "", file.content_type)
    except pdf_engine.UploadError as e:
        raise HTTPException(422, detail={"code": "INVALID_UPLOAD", "message": str(e)}) from e
    try:
        return verification.check(db, verification_id, sha256_bytes(data))
    except verification.VerifyError as e:
        raise HTTPException(e.status, detail={"code": "VERIFY_ERROR", "message": e.message}) from e


def error_response(e: svc.ContractError) -> JSONResponse:
    return JSONResponse(status_code=e.status, content={"detail": {"code": e.code, "message": e.message, **e.extra}})
