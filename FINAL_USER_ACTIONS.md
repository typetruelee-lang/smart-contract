# 내가 해야 할 일 (컴퓨터가 대신할 수 없는 일만)

개발 작업은 모두 끝났습니다. 아래는 **계정, 계약, 법률, 사업자 정보처럼 당신 명의로만 할 수 있는 일**입니다.
위에서부터 순서대로 진행하면 됩니다. 값을 넣어야 하는 곳은 모두 `.env`(운영은 Secret Manager)이고, 코드를 고칠 필요는 없습니다.

---

## [ ] 1. 앱인토스 담당자에게 사전 문의 (가장 먼저)

- **무엇을:** 두 가지를 확인받습니다.
  - ① "계약서의 SHA-256 디지털 지문을 블록체인에 기록하는 유료 기능(자산·토큰·지갑 없음)"이 등록 가능한지
  - ② 이 기능의 결제를 인앱결제(IAP)로 받아야 하는지, 토스페이로 받아야 하는지
- **왜:** 앱인토스는 가상자산 관련 기능(소유·이전·저장·거래·발행)을 등록할 수 없습니다. 우리 기능은 해당하지 않도록 설계했지만, 심사는 전체 맥락을 봅니다. 결제 방식도 디지털 재화에 따라 달라집니다. 자세한 내용은 `TOSS_POLICY_NOTES.md`에 있습니다.
- **어디서:** 앱인토스 개발자센터 → 채널톡 문의
- **필요한 정보:** 서비스 소개 한 줄("계약서는 내가 보관하고, 계약의 디지털 지문은 검증할 수 있게 합니다"), `FINAL_REVIEW/07-complete.png`, `09-blockchain.png` 스크린샷
- **완료 확인:** 담당자의 답변을 받았다.
  - 블록체인 기능이 불가하다면 `.env`에서 `BLOCKCHAIN_ENABLED=false`로 바꿉니다. 나머지 기능은 그대로 출시할 수 있습니다.
  - 문의할 때 "지갑·코인 없이 OpenTimestamps로 문서 지문만 비트코인에 무료 기록, 사용자는 코인을 보거나 다루지 않음"이라고 설명하세요 (`TOSS_LAUNCH_AUDIT.md` 2장).

## [ ] 2. 사업자 등록 · 앱인토스 개발자 계정 · 서비스 등록

- **무엇을:** 앱인토스 콘솔 가입 → 워크스페이스 생성 → 미니앱 등록 (앱 이름: `굳건`, 등록 ID: `goodgun`)
- **왜:** 토스 로그인, 결제, 배포를 하려면 등록된 앱이 필요합니다.
- **어디서:** https://developers-apps-in-toss.toss.im 콘솔
- **필요한 정보:** 사업자등록번호, 대표자 정보, 정산 계좌, 고객센터 연락처, 서비스 아이콘·설명
- **앱 이름·소개 문구 (콘솔에 그대로 붙여 넣으세요):**
  - 앱 이름: `굳건` (영문 GoodGun) · 등록 ID: `goodgun`
  - 한 줄 소개: 흔들리지 않는 약속, 전자계약 굳건
  - 소개: 차용증·용역·거래 계약서와 고용노동부 표준 근로계약서를 휴대폰으로 쓰고, 상대방과 전자서명까지 한 번에 끝내요. 완성된 계약서의 디지털 지문을 남겨 두면 나중에 누구나 원본인지 확인할 수 있어요. '굳건'은 '굳건하다'에서 온 이름으로, 어떤 외풍이나 분쟁에도 흔들리지 않고 바위처럼 든든하게 약속을 지탱한다는 뜻이에요.
- **완료 확인:** 콘솔에 앱이 보인다.
  - 앱 이름을 바꿨다면 `frontend/apps-in-toss.config.ts`의 `appName`과 `frontend/.env.toss`의 `VITE_AIT_APP_NAME`을 같은 값으로 맞춥니다.

## [ ] 3. 토스 로그인 설정 (mTLS 인증서 · 복호화 키)

- **무엇을:** 콘솔에서 토스 로그인을 켜고 mTLS 인증서와 사용자 정보 복호화 키를 발급받습니다.
- **왜:** 서버가 로그인 코드를 사용자 정보로 바꾸려면 인증서가 필요합니다.
- **어디서:** 앱인토스 콘솔 → 토스 로그인
- **필요한 정보:** 인증서 파일(.crt/.key), 복호화 키, AAD
- **입력할 곳(운영 .env):** `TOSS_PROVIDER=production`, `TOSS_MTLS_CERT_PATH`, `TOSS_MTLS_KEY_PATH`, `TOSS_DECRYPTION_KEY`, `TOSS_AAD`
- **완료 확인:** 샌드박스 앱에서 "토스로 로그인" 성공 → `/admin`의 Providers에서 toss가 `production`(운영)으로 표시됨

## [ ] 4. 인앱결제 상품 등록 (블록체인 기록 990원)

- **무엇을:** 비소모성/소모성 1회 결제 상품을 등록합니다(예: `blockchain_record_990`).
- **왜:** 유료 기록 기능의 결제에 필요합니다.
- **어디서:** 앱인토스 콘솔 → 인앱결제
- **입력할 곳:** `PAYMENT_PROVIDER=production`, `TOSS_IAP_SKU_BLOCKCHAIN=<상품 ID>`, 가격은 `BLOCKCHAIN_PRICE`
- **완료 확인:** 샌드박스에서 결제 → 기록 완료. `/admin`에서 payment가 `production`으로 표시됨
- **참고:** 서버측 주문 검증 API 호출부는 콘솔 문서의 최신 명세를 확인한 뒤 연결해야 합니다(`KNOWN_ISSUES.md` #1). 명세를 받으면 개발자가 30분 안에 연결할 수 있는 작업입니다.
- **건너뛰어도 됩니다:** 처음에는 `BLOCKCHAIN_PRICE=0`(무료 기록)으로 출시하면 이 단계 없이 시작할 수 있습니다. OpenTimestamps는 기록 비용이 0원입니다.

## [ ] 5. 본인확인 · 전자서명 사업자 계약 (토스인증 권장)

- **무엇을:** 토스인증(본인확인 + 전자서명) 가맹 계약을 맺고 Client ID/Secret을 받습니다.
- **왜:** 지금 개발 환경의 본인확인과 서명은 모의(mock) 방식입니다. 법적 효력이 있는 전자서명과 본인확인을 하려면 인증 사업자가 필요합니다. 앱인토스 SDK에 토스인증서 서명 기능(`appsInTossSignTossCert`)이 있어 가장 자연스럽게 맞습니다.
- **어디서:** https://toss.im/tosscert (제휴 문의)
- **입력할 곳:** `IDENTITY_PROVIDER=production`, `SIGNATURE_PROVIDER=production`, `TOSS_CERT_CLIENT_ID`, `TOSS_CERT_CLIENT_SECRET`
- **완료 확인:** 실제 휴대폰으로 본인확인·서명 성공 → 전자계약 확인서의 서명 방식에 `production`이 표시됨

## [ ] 6. 디지털 지문 기록(블록체인) 운영 설정 — OpenTimestamps 권장 (지갑 불필요)

- **무엇을:** 운영 `.env`에 아래 값을 넣습니다. **지갑을 만들거나 코인을 살 필요가 없습니다.**
  ```
  BLOCKCHAIN_PROVIDER=opentimestamps
  BLOCKCHAIN_PRICE=0          # 무료 기록으로 출시 (인앱결제 연동 후 유료 전환 가능)
  ANCHOR_MODE=single
  ```
- **왜:** OpenTimestamps는 문서 지문을 비트코인에 무료로 기록합니다. 회사가 가상자산을 보유하지 않아 앱인토스 정책 위험이 가장 낮습니다. 자세한 비교는 `TOSS_LAUNCH_AUDIT.md` 2장에 있습니다.
- **서버 네트워크:** 운영 서버에서 다음 주소로 나가는 HTTPS를 허용합니다.
  - 제출: `a.pool.opentimestamps.org`, `b.pool.opentimestamps.org`, `a.pool.eternitywall.com`
  - 증명 완성(실서버는 이 주소로 증명을 돌려줌): `alice.btc.calendar.opentimestamps.org`, `bob.btc.calendar.opentimestamps.org`, `finney.calendar.eternitywall.com`
  - 블록 확인: `blockstream.info`
- **완료 확인:** 테스트 계약 1건을 [무료로 기록하기] → 1~6시간 뒤 "기록 완료 · 비트코인 블록 #…"이 표시되고, `.ots` 파일과 PDF를 opentimestamps.org에 올리면 확인됩니다.
- (선택) EVM 체인을 쓰려면 운영 지갑, 가스비 코인, 컨트랙트 배포가 필요합니다. 권장하지 않습니다.

## [ ] 6-1. 토스 로그인 '연결 끊기' 콜백 등록

- **무엇을:** 앱인토스 콘솔의 토스 로그인 설정에서 연결 끊기 콜백 URL `https://API도메인/api/auth/toss/unlink`와 Basic 인증 아이디·비밀번호를 등록합니다. 같은 값을 `TOSS_UNLINK_BASIC_AUTH=아이디:비밀번호`로 넣습니다(Secret Manager).
- **왜:** 사용자가 토스에서 서비스 연결을 끊으면 우리 서버가 그 계정을 자동으로 탈퇴 처리합니다(개인정보 삭제).
- **완료 확인:** 샌드박스에서 연결 끊기 → 서버 로그에 콜백 수신 → 다시 로그인하면 새 계정입니다.

## [ ] 7. 운영 서버 · 도메인 · 비밀값 저장소

- **무엇을:** 클라우드 계정(AWS/GCP 등)에 PostgreSQL, Redis, 컨테이너 실행 환경, Secret Manager를 만들고 도메인과 HTTPS를 연결합니다.
- **왜:** 앱인토스 번들은 토스가 호스팅하고, API 서버는 우리가 운영해야 합니다.
- **어디서:** 클라우드 콘솔 + 도메인 등록업체
- **필요한 정보:** 결제 수단, 도메인. 설정 순서는 `DEPLOYMENT.md`에 있습니다.
- **입력할 곳:** `APP_ENV=production`, `PUBLIC_BASE_URL=https://도메인`, `CORS_ORIGINS`(토스 WebView 출처 — 담당자 확인), `COOKIE_SECURE=true`, `KEY_PROVIDER=secret_manager`, `ADMIN_TOKEN`
- **완료 확인:** `https://도메인/admin?token=...`에서 **PRODUCTION: READY**가 표시된다.

## [ ] 8. 개인정보처리방침 · 이용약관 · 보존 정책 법률 검토

- **무엇을:** 변호사(또는 개인정보 전문가)에게 `PRIVACY_CHECKLIST.md`와 `LEGAL_REVIEW_CHECKLIST.md`를 전달해 검토받고, 방침과 약관 문서를 확정합니다.
- **왜:** 전자서명법, 전자문서법, 개인정보보호법, 근로기준법(근로계약서 보존의무 3년) 등이 관련되며, 템플릿 문구도 검토가 필요합니다.
- **필요한 정보:** 사업자 정보, 개인정보 보호책임자, 위탁업체(클라우드, 토스인증 등)
- **완료 확인:** 방침·약관 URL을 앱인토스 콘솔에 등록했고, `backend/retention_policies.yaml`의 기간과 안내 문구를 검토 결과대로 수정했다(필요하면 개발자에게 요청).

## [ ] 8-1. 확인서 발급자(회사) 정보 입력 · 안내 문구 최종 확인

- **무엇을:** `.env`에 `COMPANY_NAME`, `COMPANY_BIZ_NO`, `COMPANY_REPRESENTATIVE`, `COMPANY_ADDRESS`, `COMPANY_CONTACT`를 입력합니다. 앱의 안내 문구와 이용약관·개인정보처리방침 **초안**(`/terms`, `/privacy`)을 변호사에게 검토받습니다.
- **왜:** '전자계약 체결 확인서'의 발급자 칸에 사업자 정보가 표시됩니다(지금은 "사업자명 입력 필요"). 약관과 방침은 법률 검토 전 초안입니다.
- **어디에 있나:** 안내 문구 위치 목록은 `LEGAL_REVIEW_CHECKLIST.md` 6번에 있습니다.
- **완료 확인:** 확인서 PDF에 회사 정보가 표시되고, `/terms`·`/privacy`의 "초안" 표시를 확정본으로 교체했다(개발자에게 문구만 전달하면 됩니다).

## [ ] 9. 앱인토스 번들 빌드 · 업로드 · 검수 제출

- **무엇을:** 다음 순서로 진행합니다.
  1. `frontend/.env.toss`에 운영 API 주소를 입력합니다.
  2. `make ait`를 실행합니다(`goodgun.ait` 생성).
  3. `cd frontend && npx ait deploy --api-key <콘솔 API 키>`로 업로드합니다.
  4. 콘솔에서 검수를 요청합니다.
- **왜:** 앱인토스 배포는 콘솔 권한이 있는 사람만 할 수 있습니다.
- **필요한 정보:** 콘솔 API 키, 스크린샷(`FINAL_REVIEW/`), 앱 설명
- **완료 확인:** `TOSS_SUBMISSION_CHECKLIST.md`의 모든 항목에 체크하고, 검수 승인 알림을 받았다.

## [ ] 10. 출시 후

- 정기 품질점검(뒤로가기 동작, 테스트 키 잔존 등) 알림이 오면 14일 안에 개선합니다. `RELEASE_CHECKLIST.md`를 참고하세요.
