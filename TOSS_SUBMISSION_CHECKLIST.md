# 앱인토스 제출 체크리스트

## 2026-12-22 출시 전 재점검 결과 (먼저 읽기)

**코드에서 고친 것 (테스트 추가, 이전 코드에서는 실패함을 확인)**
- 상대방 서명이 바뀐 계약 내용으로 따라가던 문제(위조 미리보기 PDF) → 새 버전은 서명을 비우고, 미리보기는 모든 쪽에 '미리보기 · 효력 없음' 워터마크
- 두 사람이 동시에 서명하면 계약이 영원히 '서명 중'에 멈추던 문제 → 계약 행 잠금
- 수백 바이트짜리 거대 쪽 PDF 로 서버 메모리를 수 GB 쓰게 하던 문제 → 쪽 크기(A2) 제한, OCR 픽셀 상한
- 위조한 X-Forwarded-For 로 요청 제한을 우회하던 문제 → 사설망 프록시만 신뢰 (`FORWARDED_ALLOW_IPS`)
- 디지털 지문 기록: 확인 조회 오류 한 번에 영구 '실패'가 되던 문제, 사용자가 외부 호출을 반복시키던 문제
- **실서버 확인으로 발견:** OpenTimestamps 실서버는 증명에 다른 주소를 적어서, 이전 코드는 기록이 영원히 '확인 중'에 머물렀음 → 수정

**디지털 지문 기록(코인 연동) = 무료로 유지** — `BLOCKCHAIN_PROVIDER=opentimestamps`, `BLOCKCHAIN_PRICE=0` (`.env.example` 기본값).
지갑·코인·결제 없이 비트코인에 기록되고, 실서버 제출·조회까지 확인함. 앱인토스가 불허하면 `BLOCKCHAIN_ENABLED=false` 한 줄로 끄면 됨.

**오늘 제출을 막는 것 (코드로 해결 불가 — 계정·계약 필요)**
1. ⛔ **토스인증(본인확인·전자서명) 미연동**: 운영 provider 는 골격만 있음. 운영 모드 서버는 모의 서명으로 시작하지 않도록 막혀 있음(의도). 가맹 계약·API 명세·키가 있어야 연동 가능
2. ⛔ 앱인토스 콘솔 앱 등록·토스 로그인 mTLS 인증서 (사업자 명의 계정 필요)
3. ⛔ 운영 서버·API 도메인(HTTPS) — `.env.toss` 의 `VITE_API_BASE_URL` 에 넣어 `.ait` 를 다시 빌드해야 함
4. ⚠ 블록체인 기능 정책 문의 답변, 약관·방침 법률 검토

## 준비 (개발 완료 ✅ / 사용자 할 일 ⬜)

| 항목 | 상태 | 비고 |
|---|---|---|
| 앱인토스 SDK 연동 (`@apps-in-toss/web-framework` 3.6.0) | ✅ | `frontend/src/lib/tossBridge.ts` — TossAuth.login, IAP, Share, File.saveBase64 |
| 앱인토스 설정 파일 | ✅ | `frontend/apps-in-toss.config.ts` (appName, 브랜드 색 #3182F6, 내비게이션 바, 클립보드 권한) |
| `.ait` 번들 빌드 | ✅ | `make ait` → `frontend/goodgun.ait` (개발 컨테이너에서 빌드 성공 확인) |
| 토스 런타임 인증(Bearer 토큰, 교차 도메인) | ✅ | `VITE_RUNTIME=toss`, 백엔드 `X-Auth-Mode: token` |
| 뒤로가기 동작 | ✅ | 모든 화면 상단 뒤로가기 + 브라우저 뒤로가기 E2E 통과 |
| 테스트용 키·Mock 잔존 금지 | ✅ | 운영에서 mock 로그인·장애 주입 API 404, mock provider 사용 시 오류 |
| 모바일 레이아웃 | ✅ | 가로 스크롤 없음, 버튼 높이 48px 이상 (E2E 검사) |
| 한국어 쉬운 문구 / 블록체인 용어 최소화 | ✅ | `FINAL_REVIEW/VISUAL_REVIEW.md` |
| 스크린샷 | ✅ | `FINAL_REVIEW/*.png` (24장) |
| 회원 탈퇴 | ✅ | 홈 → 이름 → 내 정보 → 회원 탈퇴 |
| 토스 로그인 연결 끊기 콜백 | ✅ / ⬜ | `/api/auth/toss/unlink` 구현. 콘솔 등록은 FINAL_USER_ACTIONS 6-1번 |
| 운영 설정 가드 | ✅ | 개발용 로그인·결제·서명이 켜져 있으면 운영 서버가 시작되지 않음 |
| 디지털 지문 기록 = OpenTimestamps (지갑·코인 없음) | ✅ | `TOSS_LAUNCH_AUDIT.md` 2장 · FINAL_USER_ACTIONS 6번 |
| 블록체인 기능 정책 확인 | ⬜ | FINAL_USER_ACTIONS 1번 |
| 콘솔 앱 등록 · appName 일치 | ⬜ | 2번 |
| 토스 로그인 mTLS · 복호화 키 | ⬜ | 3번 |
| IAP 상품 등록 · SKU | ⬜ | 4번 |
| 운영 API 도메인 · HTTPS · CORS | ⬜ | 7번 |
| `frontend/.env.toss`에 운영 API 주소 | ⬜ | `VITE_API_BASE_URL=https://api.도메인` |
| 개인정보처리방침·이용약관 URL | ⬜ | 8번 |
| 고객센터 연락처 | ⬜ | 콘솔 |

## 빌드 · 업로드 순서

```bash
cp frontend/.env.toss.example frontend/.env.toss   # 운영 API 주소 입력
make ait                                           # → frontend/goodgun.ait
cd frontend && npx ait deploy --api-key <콘솔에서 발급한 키>
```

업로드한 뒤 콘솔에서 **샌드박스 테스트 → 검수 요청** 순서로 진행합니다.

## 샌드박스에서 직접 확인할 것 (실기기)

- [ ] 토스로 로그인
- [ ] 템플릿으로 계약 작성 → 초대 링크 공유(카카오톡 등) → 상대방 토스 앱에서 열림
- [ ] 토스인증 본인확인 · 서명 (가맹 후)
- [ ] 계약서 PDF 저장 → 휴대폰 파일 앱에서 열림
- [ ] [무료로 기록하기](또는 인앱결제) → 1~6시간 뒤 기록 완료 → 확인서에 비트코인 블록 표시 → `.ots` 파일 검증
- [ ] 회원 탈퇴 · 토스에서 연결 끊기
- [ ] 검증 QR 코드를 휴대폰 카메라로 스캔 → 검증 페이지 열림
- [ ] 뒤로가기 · 앱 재진입 · 로그인 만료 후 재로그인
