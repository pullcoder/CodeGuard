"""DB 모델. 모든 프로젝트 데이터는 사용자 소유권(users.id)에 연결된다."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


def uid() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def ts(nullable: bool = False, default: bool = True) -> Mapped[Any]:
    return mapped_column(DateTime(timezone=True), nullable=nullable, default=utcnow if default else None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = uid()
    email: Mapped[str] = mapped_column(String(254), unique=True)
    # Argon2id 해시 (salt 포함). 평문은 저장하지 않는다.
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = ts()
    # 가입 시 보여 준 개인정보 처리 안내의 버전과 시각 (회원 정보는 계약 이행 근거로 처리하며 동의를 강제하지 않는다)
    consent_version: Mapped[str] = mapped_column(String(20))
    consent_at: Mapped[datetime] = ts()
    # 만 14세 이상 확인 시각 (개인정보 보호법 제22조의2). 이 기능 이전 가입자는 비어 있다
    age_confirmed_at: Mapped[datetime | None] = ts(nullable=True, default=False)
    password_changed_at: Mapped[datetime | None] = ts(nullable=True, default=False)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = ts(nullable=True, default=False)
    last_login_at: Mapped[datetime | None] = ts(nullable=True, default=False)


class UserSession(Base):
    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = uid()
    # 쿠키 토큰의 SHA-256. 토큰 원문은 저장하지 않는다.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = ts()
    expires_at: Mapped[datetime] = ts(default=False)

    user: Mapped[User] = relationship(lazy="joined")


class AuthEvent(Base):
    """접속 기록 (로그인 성공·실패, 로그아웃, 가입)."""

    __tablename__ = "auth_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    event: Mapped[str] = mapped_column(String(32))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = ts()


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("user_id", "name"),)

    id: Mapped[uuid.UUID] = uid()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(300), default="")
    language: Mapped[str] = mapped_column(String(20), default="python")
    source_type: Mapped[str | None] = mapped_column(String(10))  # zip | github
    source_name: Mapped[str | None] = mapped_column(String(300))  # 파일명 또는 URL
    source_commit: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = ts()
    updated_at: Mapped[datetime] = ts()


class FileBlob(Base):
    """파일 내용. SHA-256 체크섬으로 중복 저장을 막는다."""

    __tablename__ = "file_blobs"

    checksum: Mapped[str] = mapped_column(String(64), primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    size: Mapped[int] = mapped_column(Integer)


class SourceFile(Base):
    __tablename__ = "source_files"
    __table_args__ = (UniqueConstraint("project_id", "path"),)

    id: Mapped[uuid.UUID] = uid()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    path: Mapped[str] = mapped_column(String(1024))
    checksum: Mapped[str] = mapped_column(ForeignKey("file_blobs.checksum"))
    size: Mapped[int] = mapped_column(Integer)
    line_count: Mapped[int] = mapped_column(Integer)


class AnalysisJob(Base):
    __tablename__ = "analysis_jobs"
    __table_args__ = (UniqueConstraint("project_id", "number"),)

    id: Mapped[uuid.UUID] = uid()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", index=True)
    options: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = ts()
    started_at: Mapped[datetime | None] = ts(nullable=True, default=False)
    completed_at: Mapped[datetime | None] = ts(nullable=True, default=False)
    error: Mapped[str | None] = mapped_column(String(500))
    semgrep_version: Mapped[str] = mapped_column(String(40), default="")
    ruleset_version: Mapped[str] = mapped_column(String(80), default="")
    model_name: Mapped[str | None] = mapped_column(String(120))
    test_coverage: Mapped[float | None] = mapped_column(Float)
    # AI 저장소 요약 {summary, architecture, risk_areas: [{path, reason}], recommendations: [...]}
    ai_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # 의존성 취약점 조회 결과 {status: ok|failed, packages, vulnerable}. 꺼져 있으면 None
    dep_scan: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("analysis_jobs.id", ondelete="SET NULL"))
    applied_issue_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))

    project: Mapped[Project] = relationship(lazy="select")


class AnalysisFile(Base):
    """분석 시점의 파일 스냅샷."""

    __tablename__ = "analysis_files"

    id: Mapped[uuid.UUID] = uid()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_jobs.id", ondelete="CASCADE"), index=True)
    path: Mapped[str] = mapped_column(String(1024))
    checksum: Mapped[str] = mapped_column(ForeignKey("file_blobs.checksum"))
    size: Mapped[int] = mapped_column(Integer)
    line_count: Mapped[int] = mapped_column(Integer)


class AnalysisResult(Base):
    __tablename__ = "analysis_results"

    id: Mapped[uuid.UUID] = uid()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_jobs.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_files.id", ondelete="CASCADE"))
    rule_id: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(10))  # semgrep | llm
    severity: Mapped[str] = mapped_column(String(10))
    cwe: Mapped[str | None] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    line_start: Mapped[int] = mapped_column(Integer)
    line_end: Mapped[int] = mapped_column(Integer)
    fingerprint: Mapped[str] = mapped_column(String(64))
    triage: Mapped[str] = mapped_column(String(20), default="open")
    # 오탐 처리 주체: user(직접 표시) | memory(이전에 표시한 같은 이슈) | rule(프로젝트에서 숨긴 규칙) | ai(AI 판단)
    triage_by: Mapped[str | None] = mapped_column(String(10))

    file: Mapped[AnalysisFile] = relationship(lazy="joined")
    review: Mapped["AiReview | None"] = relationship(lazy="joined", uselist=False, cascade="all, delete-orphan")


class AiReview(Base):
    """AI 분석 결과. 검토 대상이며 원본 코드에 자동 반영하지 않는다."""

    __tablename__ = "ai_reviews"

    id: Mapped[uuid.UUID] = uid()
    result_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_results.id", ondelete="CASCADE"), unique=True)
    cause: Mapped[str] = mapped_column(Text)
    impact: Mapped[str] = mapped_column(Text)
    condition: Mapped[str] = mapped_column(Text)
    recommendation: Mapped[str] = mapped_column(Text)
    confidence: Mapped[str] = mapped_column(String(10))
    model_name: Mapped[str] = mapped_column(String(120))
    patch: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # AI 가 정적 분석 결과를 오탐으로 판단했는지 (연구 실험의 결합 방식에서 사용)
    false_positive_likely: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = ts()


class TestCase(Base):
    """AI 가 생성한 테스트와 격리 실행 결과 (함수 1개 = 테스트 파일 1개)."""

    __tablename__ = "test_cases"
    __test__ = False  # pytest 수집 대상 아님

    id: Mapped[uuid.UUID] = uid()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_jobs.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_files.id", ondelete="CASCADE"))
    function: Mapped[str] = mapped_column(String(200))
    line_start: Mapped[int] = mapped_column(Integer)
    line_end: Mapped[int] = mapped_column(Integer)
    framework: Mapped[str] = mapped_column(String(20), default="pytest")
    code: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text, default="")
    model_name: Mapped[str] = mapped_column(String(120))
    # passed | failed | error | not_run
    status: Mapped[str] = mapped_column(String(10), default="not_run")
    tests_total: Mapped[int] = mapped_column(Integer, default=0)
    tests_passed: Mapped[int] = mapped_column(Integer, default=0)
    tests_failed: Mapped[int] = mapped_column(Integer, default=0)
    tests_error: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    coverage: Mapped[float | None] = mapped_column(Float)
    output: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = ts()

    file: Mapped[AnalysisFile] = relationship(lazy="joined")


class Suppression(Base):
    """프로젝트별 오탐 기억. 다음 분석부터 자동으로 오탐 처리한다.

    kind=issue: 같은 fingerprint(규칙·경로·코드 줄)의 이슈, kind=rule: 이 프로젝트에서 해당 규칙 전체
    """

    __tablename__ = "suppressions"
    __table_args__ = (UniqueConstraint("project_id", "kind", "key"),)

    id: Mapped[uuid.UUID] = uid()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # issue | rule
    key: Mapped[str] = mapped_column(String(200))  # fingerprint 또는 rule_id
    rule_id: Mapped[str] = mapped_column(String(200))
    path: Mapped[str | None] = mapped_column(String(1024))
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = ts()
