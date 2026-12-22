"""애플리케이션 설정.

모든 비밀값은 환경변수(.env / .env.local / Secret Manager)로만 주입한다.
실제 키가 없으면 각 provider 는 mock 으로 동작하고, 그 사실은 /api/admin/status 에 표시된다.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(ROOT_DIR / ".env.local")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: Literal["development", "test", "production"] = "development"
    APP_NAME: str = "굳건"
    PUBLIC_BASE_URL: str = "http://localhost:5173"
    CORS_ORIGINS: str = "http://localhost:5173"

    DATABASE_URL: str = "postgresql+psycopg://contract:contract@localhost:5432/contract"
    REDIS_URL: str = "redis://localhost:6379/0"

    # 인증 / 세션
    JWT_SECRET: str = ""
    SESSION_TTL_MINUTES: int = 60
    COOKIE_SECURE: bool = False

    # 암호화 키 관리
    KEY_PROVIDER: Literal["env", "secret_manager"] = "env"
    DATA_ENCRYPTION_KEY: str = ""  # base64 32 bytes (개발용)
    DATA_ENCRYPTION_KEY_VERSION: str = "v1"
    SECRET_MANAGER_BACKEND: str = ""  # aws | gcp
    SECRET_MANAGER_KEY_ID: str = ""

    # Provider 선택 (mock | development | production)
    TOSS_PROVIDER: str = "mock"
    TOSS_API_BASE_URL: str = "https://apps-in-toss-api.toss.im"
    TOSS_MTLS_CERT_PATH: str = ""
    TOSS_MTLS_KEY_PATH: str = ""
    TOSS_DECRYPTION_KEY: str = ""
    TOSS_AAD: str = ""

    PAYMENT_PROVIDER: str = "mock"
    TOSS_IAP_SKU_BLOCKCHAIN: str = ""
    # 토스 로그인 '연결 끊기' 콜백 Basic 인증 (콘솔에 등록한 값, "아이디:비밀번호"). 비어 있으면 콜백 비활성.
    TOSS_UNLINK_BASIC_AUTH: str = ""

    SIGNATURE_PROVIDER: str = "mock"
    IDENTITY_PROVIDER: str = "mock"
    TOSS_CERT_CLIENT_ID: str = ""
    TOSS_CERT_CLIENT_SECRET: str = ""

    OCR_PROVIDER: str = "local"
    OCR_PROVIDER_A_URL: str = ""
    OCR_PROVIDER_A_SECRET: str = ""
    OCR_PROVIDER_B_API_KEY: str = ""

    BLOCKCHAIN_ENABLED: bool = True
    BLOCKCHAIN_PROVIDER: str = "mock"  # mock | evm | opentimestamps
    BLOCKCHAIN_NETWORK: str = "mock"
    BLOCKCHAIN_RPC_URL: str = ""
    BLOCKCHAIN_PRIVATE_KEY: str = ""
    BLOCKCHAIN_CONTRACT_ADDRESS: str = ""
    BLOCKCHAIN_EXPLORER_TX_URL: str = ""
    BLOCKCHAIN_CONFIRMATIONS: int = 1
    # OpenTimestamps (운영 권장: 지갑·코인 불필요, 비트코인에 무료 기록)
    OTS_CALENDARS: str = "https://a.pool.opentimestamps.org,https://b.pool.opentimestamps.org,https://a.pool.eternitywall.com"
    # 대기 증명을 완성 증명으로 바꿀 때 조회해도 되는 calendar 도메인 (공식 OTS 클라이언트의 기본 화이트리스트와 같음)
    OTS_UPGRADE_HOSTS: str = "*.calendar.opentimestamps.org,*.calendar.eternitywall.com,*.calendar.catallaxy.com"
    OTS_POLL_SECONDS: int = Field(default=1800, ge=60)
    OTS_HTTP_TIMEOUT: float = 10.0
    BITCOIN_EXPLORER_API: str = "https://blockstream.info/api"
    BITCOIN_EXPLORER_WEB: str = "https://blockstream.info"
    ANCHOR_MODE: Literal["single", "merkle"] = "single"
    ANCHOR_MAX_ATTEMPTS: int = 5
    ANCHOR_RETRY_BASE_SECONDS: int = 5

    BLOCKCHAIN_PRICE: int = Field(default=990, ge=0)

    # 업로드
    MAX_UPLOAD_MB: int = 10
    MAX_PDF_PAGES: int = 30

    # 보존 정책
    RETENTION_POLICY_FILE: str = str(BACKEND_DIR / "retention_policies.yaml")

    # Rate limit (요청/분)
    RATE_LIMIT_PER_MINUTE: int = 120
    RATE_LIMIT_AUTH_PER_MINUTE: int = 20
    RATE_LIMIT_UPLOAD_PER_MINUTE: int = 10
    RATE_LIMIT_VERIFY_PER_MINUTE: int = 30

    ADMIN_TOKEN: str = ""  # production 에서 /api/admin 접근용

    # 발급자(회사) 정보 — 전자계약 확인서에 표시 (사업자 등록 후 입력)
    COMPANY_NAME: str = "(사업자명 입력 필요)"
    COMPANY_BIZ_NO: str = ""
    COMPANY_REPRESENTATIVE: str = ""
    COMPANY_ADDRESS: str = ""
    COMPANY_CONTACT: str = ""
    CONSENT_VERSION: str = "2026-09-30"  # 서명 전 동의 문구 버전 (문구를 바꾸면 날짜를 올린다)
    PDF_BROWSER_EXECUTABLE: str = ""
    TEST_RESULTS_PATH: str = str(ROOT_DIR / "test-results" / "summary.json")

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    def production_violations(self) -> list[str]:
        """운영(APP_ENV=production)에서 절대 허용하면 안 되는 설정. 하나라도 있으면 서버가 시작되지 않는다.
        (mock 로그인 = 아무 계정으로나 로그인, mock 결제 = 결제 없이 기록, mock 서명 = 법적 효력 없음)"""
        v = []
        if self.TOSS_PROVIDER != "production":
            v.append("TOSS_PROVIDER=production 이어야 해요 (개발용 로그인은 누구나 다른 사람으로 로그인할 수 있어요).")
        if self.IDENTITY_PROVIDER != "production" or self.SIGNATURE_PROVIDER != "production":
            v.append("IDENTITY_PROVIDER / SIGNATURE_PROVIDER=production 이어야 해요 (모의 서명은 법적 효력이 없어요).")
        if self.BLOCKCHAIN_ENABLED:
            if self.BLOCKCHAIN_PROVIDER not in ("opentimestamps", "evm"):
                v.append("BLOCKCHAIN_PROVIDER 는 opentimestamps(권장) 또는 evm 이어야 해요. 기능을 끄려면 BLOCKCHAIN_ENABLED=false.")
            if self.BLOCKCHAIN_PRICE > 0 and self.PAYMENT_PROVIDER != "production":
                v.append("유료 기록(BLOCKCHAIN_PRICE>0)에는 PAYMENT_PROVIDER=production 이 필요해요. 결제 연동 전이면 BLOCKCHAIN_PRICE=0(무료 기록).")
        if not self.COOKIE_SECURE:
            v.append("COOKIE_SECURE=true 여야 해요.")
        return v

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
