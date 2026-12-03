"""API 요청·응답 스키마. JSON 키는 camelCase (docs/API.md, frontend/src/api/types.ts 와 동일)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]
Status = Literal["PENDING", "PREPROCESSING", "STATIC_ANALYSIS", "AI_ANALYSIS", "TEST_GENERATION", "TEST_EXECUTION", "COMPLETED", "FAILED", "CANCELLED"]
SEVERITIES: list[str] = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]
RUNNING: set[str] = {"PENDING", "PREPROCESSING", "STATIC_ANALYSIS", "AI_ANALYSIS", "TEST_GENERATION", "TEST_EXECUTION"}


class Model(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, serialize_by_alias=True)


# ---------- 인증 ----------


class RegisterRequest(Model):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)
    age_confirmed: bool = False  # 만 14세 이상 확인


class ChangePasswordRequest(Model):
    current_password: str = Field(max_length=128)
    new_password: str = Field(max_length=128)


class LoginRequest(Model):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class DeleteAccountRequest(Model):
    password: str = Field(max_length=128)


class UserOut(Model):
    id: str
    email: str
    created_at: datetime


class AuthResponse(Model):
    user: UserOut


# ---------- 프로젝트 ----------


class ProjectRequest(Model):
    name: str = Field(max_length=200)
    description: str | None = Field(default=None, max_length=1000)


class GithubImportRequest(Model):
    url: str = Field(max_length=300)


class AnalysisSummary(Model):
    id: str
    number: int
    status: Status
    created_at: datetime
    severity_counts: dict[str, int]
    issue_count: int


class ProjectOut(Model):
    id: str
    name: str
    description: str
    language: Literal["python"] = "python"
    source: dict | None
    file_count: int
    line_count: int
    created_at: datetime
    updated_at: datetime
    latest_analysis: AnalysisSummary | None


class SourceFileOut(Model):
    id: str
    path: str
    language: str = "python"
    analyzed: bool = True
    checksum: str
    size: int
    line_count: int


class FileContentOut(Model):
    file_id: str
    path: str
    content: str


# ---------- 분석 ----------


class AnalysisOptions(Model):
    ai_review: bool = True
    generate_tests: bool = False


class LanguageStat(Model):
    language: str
    files: int
    analyzed: bool


class RiskArea(Model):
    path: str
    reason: str


class AiSummaryOut(Model):
    summary: str
    architecture: str = ""
    risk_areas: list[RiskArea] = []
    recommendations: list[str] = []


class ToolVersions(Model):
    semgrep: str
    ruleset: str
    model: str | None


class DepScanOut(Model):
    status: Literal["ok", "failed"]
    packages: int
    vulnerable: int


class AnalysisOut(Model):
    id: str
    project_id: str
    number: int
    status: Status
    options: AnalysisOptions
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    duration_ms: int | None
    severity_counts: dict[str, int]
    issue_count: int
    false_positive_count: int = 0
    source_counts: dict[str, int]
    file_count: int
    languages: list[LanguageStat] = []
    ai_summary: AiSummaryOut | None = None
    tool_versions: ToolVersions
    error: str | None
    test_coverage: float | None = None
    dep_scan: DepScanOut | None = None
    parent_analysis_id: str | None
    applied_issue_id: str | None


class Patch(Model):
    line_start: int
    line_end: int
    original: list[str]
    replacement: list[str]


class AiReviewOut(Model):
    cause: str
    impact: str
    condition: str
    recommendation: str
    confidence: Literal["low", "medium", "high"]
    model_name: str
    patch: Patch | None
    false_positive_likely: bool = False


class IssueOut(Model):
    id: str
    analysis_id: str
    file_id: str
    path: str
    rule_id: str
    source: Literal["semgrep", "llm", "osv"]
    severity: Severity
    cwe: str | None
    title: str
    message: str
    line_start: int
    line_end: int
    fingerprint: str
    triage: Literal["open", "false_positive"]
    triage_by: Literal["user", "memory", "rule", "ai"] | None = None
    ai_review: AiReviewOut | None


class TriageRequest(Model):
    triage: Literal["open", "false_positive"]


class SuppressionOut(Model):
    id: str
    kind: Literal["issue", "rule"]
    rule_id: str
    path: str | None
    title: str
    created_at: datetime


class ComparisonOut(Model):
    base_analysis_id: str
    resolved: list[IssueOut]
    introduced: list[IssueOut]
    unchanged: int


class TestCaseOut(Model):
    id: str
    analysis_id: str
    file_id: str
    path: str
    function: str
    line_start: int
    line_end: int
    framework: str
    code: str
    rationale: str
    model_name: str
    status: Literal["passed", "failed", "error", "not_run"]
    tests_total: int
    tests_passed: int
    tests_failed: int
    tests_error: int
    duration_ms: int
    coverage: float | None
    output: str


class TestSummaryOut(Model):
    generated: int
    passed: int
    failed: int
    error: int
    not_run: int
    tests_total: int
    tests_passed: int
    coverage: float | None


class TestsOut(Model):
    summary: TestSummaryOut
    cases: list[TestCaseOut]


class MetaOut(Model):
    ai_available: bool
    model: str | None
    semgrep: str
    ruleset: str
    consent_version: str
    cve_lookup: bool = False
