"""소스코드 수집: ZIP 업로드, 공개 GitHub 저장소. 업로드된 코드는 신뢰할 수 없는 입력으로 취급한다.

- 코드를 실행하지 않는다. 텍스트로 읽어 DB에 저장할 뿐이다.
- Zip Slip(경로 순회)·절대 경로·심볼릭 링크·암호화 엔트리·실행 파일을 거부한다.
- 선언된 크기를 믿지 않고 실제로 읽은 바이트 수로 제한한다 (zip bomb).
"""

import hashlib
import io
import os
import re
import stat
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..config import get_settings
from ..errors import ApiError
from ..models import FileBlob, Project, SourceFile, utcnow

REQUIREMENTS_RE = re.compile(r"^requirements[\w.-]*\.(txt|in)$", re.I)
DOCKERFILE_RE = re.compile(r"^(dockerfile|containerfile)([.-][\w.-]+)?$|^[\w.-]+\.dockerfile$", re.I)
ENV_RE = re.compile(r"^\.env(\.[\w-]+)?$")
ENV_TEMPLATE_RE = re.compile(r"\.(example|sample|template|dist|defaults?)$", re.I)
ENV_LINE_RE = re.compile(r"^(\s*(?:export\s+)?[A-Za-z_][\w.]*\s*=\s*)(\S.*)$")
BLOCKED_EXTENSIONS = (".exe", ".dll", ".so", ".dylib", ".bin", ".msi", ".bat", ".cmd", ".com", ".scr", ".jar", ".class", ".pyc")
SKIP_PARTS = {"__pycache__", "node_modules", "dist", "build", "target", "vendor", "coverage", "bower_components", "site-packages"}
# 내용 대신 이름으로 거르는 파일: 바이너리·미디어·압축·잠금·최소화 파일
SKIP_EXTENSIONS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".bmp",
    ".svgz",
    ".pdf",
    ".zip",
    ".gz",
    ".tgz",
    ".bz2",
    ".xz",
    ".7z",
    ".rar",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".eot",
    ".mp3",
    ".mp4",
    ".mov",
    ".avi",
    ".wav",
    ".ogg",
    ".webm",
    ".psd",
    ".sqlite",
    ".db",
    ".min.js",
    ".min.css",
    ".map",
    ".lock",
)
SKIP_NAMES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock", "pipfile.lock", "composer.lock", "gemfile.lock", "cargo.lock"}

# 언어별 분석 지원 여부 (규칙·AI 리뷰). 그 외 언어는 수집·표시만 하고 비밀값 검사만 적용한다.
ANALYZED_LANGUAGES = {
    "python", "javascript", "typescript", "java", "html",
    "requirements", "toml", "yaml", "ini", "dockerfile", "env", "npm", "maven", "gradle",
}  # fmt: skip
CODE_LANGUAGES = {"python", "javascript", "typescript", "java"}  # AI 추가 탐지 대상
_EXT_LANG = {
    ".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript", ".cts": "typescript",
    ".java": "java", ".html": "html", ".htm": "html",
    ".css": "css", ".scss": "css", ".less": "css", ".vue": "vue", ".svelte": "svelte",
    ".kt": "kotlin", ".go": "go", ".rb": "ruby", ".php": "php", ".cs": "csharp", ".c": "c", ".h": "c",
    ".cpp": "cpp", ".hpp": "cpp", ".rs": "rust", ".swift": "swift", ".scala": "scala", ".sh": "shell",
    ".sql": "sql", ".md": "markdown", ".rst": "markdown", ".txt": "text", ".json": "json", ".xml": "xml",
    ".toml": "toml", ".yaml": "yaml", ".yml": "yaml", ".ini": "ini", ".cfg": "ini", ".properties": "ini",
    ".gradle": "gradle", ".kts": "gradle",
}  # fmt: skip
GITHUB_RE = re.compile(r"^https://github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100}?)(?:\.git)?(?:/tree/([A-Za-z0-9._/-]{1,100}))?/?$")


@dataclass
class Collected:
    files: dict[str, bytes]
    skipped: int


def bad(msg: str, code: str = "INVALID_ZIP") -> ApiError:
    return ApiError(400, code, msg)


def normalize_entry_path(raw: str) -> str | None:
    """안전한 상대 경로로 정규화. 위험하면 None.

    Windows 도구(PowerShell Compress-Archive 등)는 구분자로 역슬래시를 쓰므로 먼저 / 로 바꾼 뒤 검사한다.
    """
    if not raw or "\0" in raw:
        return None
    raw = raw.replace("\\", "/")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        return None
    parts = [p for p in raw.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return None
    return "/".join(parts)


def file_language(path: str) -> str:
    """파일 종류. 분석 지원 여부는 ANALYZED_LANGUAGES 로 판단한다."""
    name = PurePosixPath(path).name
    lower = name.lower()
    if ENV_RE.match(name):
        return "env"
    if REQUIREMENTS_RE.match(name):
        return "requirements"
    if DOCKERFILE_RE.match(name):
        return "dockerfile"
    if lower == "package.json":
        return "npm"
    if lower == "pom.xml":
        return "maven"
    if lower in ("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts"):
        return "gradle"
    for ext in sorted(_EXT_LANG, key=len, reverse=True):
        if lower.endswith(ext):
            return _EXT_LANG[ext]
    return "text"


def is_analyzed(path: str) -> bool:
    return file_language(path) in ANALYZED_LANGUAGES


def classify(path: str) -> str:
    """'source' | 'skip' | 'blocked'"""
    lower = path.lower()
    if lower.endswith(BLOCKED_EXTENSIONS):
        return "blocked"
    parts = PurePosixPath(path).parts
    # 숨김 폴더(.git, .venv 등)와 캐시는 건너뛴다. 숨김 파일은 .env 계열만 받는다.
    if any(p.startswith(".") or p in SKIP_PARTS for p in parts[:-1]):
        return "skip"
    if parts[-1].startswith(".") and not ENV_RE.match(parts[-1]):
        return "skip"
    if lower.endswith(SKIP_EXTENSIONS) or parts[-1].lower() in SKIP_NAMES:
        return "skip"
    return "source"  # 텍스트가 아니면 저장 단계(to_text)에서 버린다


def is_env_secret_file(path: str) -> bool:
    """실제 값이 들어 있을 수 있는 .env (템플릿 .env.example 등 제외)."""
    name = PurePosixPath(path).name
    return bool(ENV_RE.match(name)) and not ENV_TEMPLATE_RE.search(name)


def mask_env(text: str) -> str:
    """.env 파일은 값을 저장하지 않는다. 키 이름만 남기고 값을 가린다 (줄 수 유지)."""
    return "\n".join(ENV_LINE_RE.sub(r"\1***MASKED***", line) if not line.lstrip().startswith("#") else line for line in text.split("\n"))


def strip_common_root(files: dict[str, bytes]) -> dict[str, bytes]:
    """repo-main/... 처럼 폴더 하나로 감싼 ZIP이면 그 폴더를 벗긴다. 단, 그 폴더가 Python 패키지(__init__.py)면 유지한다."""
    paths = list(files)
    if not paths:
        return files
    first = paths[0].split("/")[0]
    if f"{first}/__init__.py" in files:
        return files
    if all("/" in p and p.split("/")[0] == first for p in paths):
        return {p[len(first) + 1 :]: c for p, c in files.items()}
    return files


def read_zip(data: bytes) -> Collected:
    s = get_settings()
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise bad("ZIP 파일을 읽을 수 없습니다.") from None
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > s.max_entries:
        raise bad(f"파일이 너무 많습니다. 최대 {s.max_entries}개까지 가능합니다.")
    if sum(i.file_size for i in infos) > s.max_total_bytes:
        raise bad("압축 해제 크기가 제한(200 MB)을 넘습니다.")

    files: dict[str, bytes] = {}
    skipped = 0
    total = 0
    for info in infos:
        path = normalize_entry_path(info.filename)
        if path is None:
            raise bad(f"허용되지 않는 경로가 포함되어 있습니다: {info.filename[:200]}")
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise bad(f"심볼릭 링크는 허용되지 않습니다: {path}")
        if info.flag_bits & 0x1:
            raise bad("암호화된 ZIP은 지원하지 않습니다.")
        kind = classify(path)
        if kind == "blocked":
            raise bad(f"실행 파일은 업로드할 수 없습니다: {path}")
        if kind == "skip" or info.file_size > s.max_file_bytes:
            skipped += 1
            continue
        with zf.open(info) as fh:
            content = fh.read(s.max_file_bytes + 1)
        if len(content) > s.max_file_bytes:
            skipped += 1
            continue
        total += len(content)
        if total > s.max_total_bytes:
            raise bad("압축 해제 크기가 제한(200 MB)을 넘습니다.")
        files[path] = content
    return Collected(strip_common_root(files), skipped)


def parse_github_url(url: str) -> tuple[str, str, str, str | None]:
    """(owner, repo, 표시용 URL, 브랜치). https://github.com/o/r 또는 https://github.com/o/r/tree/브랜치"""
    m = GITHUB_RE.match(url.strip())
    if not m or m.group(2) in (".", ".."):
        raise ApiError(422, "VALIDATION", "https://github.com/소유자/저장소 또는 …/tree/브랜치 형식으로 입력하세요.")
    owner, repo, branch = m.group(1), m.group(2), m.group(3)
    if branch is not None:
        branch = branch.rstrip("/")
        if ".." in branch or branch.startswith(("-", "/", ".")) or branch.endswith((".lock", ".")) or "//" in branch:
            raise ApiError(422, "VALIDATION", "브랜치 이름이 올바르지 않습니다.")
    display = f"https://github.com/{owner}/{repo}" + (f"/tree/{branch}" if branch else "")
    return owner, repo, display, branch


def clone_github(url: str) -> tuple[Collected, str]:
    """공개 저장소의 지정 브랜치(없으면 기본 브랜치) 최신 커밋만 가져온다. 훅·심볼릭 링크·자격증명 프롬프트를 비활성화한다."""
    s = get_settings()
    owner, repo, _, branch = parse_github_url(url)
    canonical = f"https://github.com/{owner}/{repo}"
    with tempfile.TemporaryDirectory(prefix="cg-clone-") as tmp:
        dest = Path(tmp) / "repo"
        env = {
            **{k: v for k, v in os.environ.items() if k.upper() in {"PATH", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE", "GIT_SSL_CAINFO"}},
            "HOME": tmp,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_ASKPASS": "/bin/false",
        }
        cmd = [
            "git",
            "-c", "protocol.allow=never",
            "-c", "protocol.https.allow=always",
            "-c", "core.symlinks=false",
            "-c", "core.hooksPath=/dev/null",
            "-c", "credential.helper=",
            "clone", "--depth", "1", "--single-branch", "--no-tags",
            *(["--branch", branch] if branch else []),
            "--filter", f"blob:limit={s.max_file_bytes}",
            "--", canonical + ".git", str(dest),
        ]  # fmt: skip
        try:
            r = subprocess.run(cmd, env=env, capture_output=True, timeout=s.git_clone_timeout, check=False)
        except subprocess.TimeoutExpired:
            raise ApiError(400, "CLONE_FAILED", "저장소를 가져오는 시간이 초과되었습니다.") from None
        if r.returncode != 0:
            raise ApiError(400, "CLONE_FAILED", "저장소를 가져올 수 없습니다. 공개 저장소인지 확인하세요.")
        commit = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True, env=env, check=False).stdout.strip()

        files: dict[str, bytes] = {}
        skipped = 0
        total = 0
        count = 0
        for root, dirs, names in os.walk(dest, followlinks=False):
            dirs[:] = [d for d in dirs if d != ".git"]
            for name in names:
                full = Path(root) / name
                rel = full.relative_to(dest).as_posix()
                count += 1
                if count > s.max_entries:
                    raise bad(f"파일이 너무 많습니다. 최대 {s.max_entries}개까지 가능합니다.", "INVALID_REPO")
                st = full.lstat()
                if not stat.S_ISREG(st.st_mode) or classify(rel) != "source" or st.st_size > s.max_file_bytes:
                    skipped += 1
                    continue
                total += st.st_size
                if total > s.max_total_bytes:
                    raise bad("저장소 크기가 제한(200 MB)을 넘습니다.", "INVALID_REPO")
                files[rel] = full.read_bytes()
        return Collected(files, skipped), commit[:40]


def to_text(raw: bytes) -> str | None:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return None if "\0" in text else text.replace("\r\n", "\n")


def line_count(text: str) -> int:
    return 0 if text == "" else len(text.split("\n"))


def store_blob(db: Session, text: str) -> tuple[str, int]:
    checksum = hashlib.sha256(text.encode()).hexdigest()
    size = len(text.encode())
    db.execute(insert(FileBlob).values(checksum=checksum, content=text, size=size).on_conflict_do_nothing())
    return checksum, size


def replace_project_files(db: Session, project: Project, collected: Collected) -> int:
    texts = {p: t for p, raw in collected.files.items() if (t := to_text(raw)) is not None}
    if not any(file_language(p) in CODE_LANGUAGES or file_language(p) == "html" for p in texts):
        raise bad("분석할 수 있는 소스 파일(Python, JavaScript/TypeScript, Java, HTML)이 없습니다.", "NO_SOURCE")
    texts = {p: mask_env(t) if file_language(p) == "env" else t for p, t in texts.items()}
    db.execute(delete(SourceFile).where(SourceFile.project_id == project.id))
    for path in sorted(texts):
        checksum, size = store_blob(db, texts[path])
        db.add(SourceFile(project_id=project.id, path=path, checksum=checksum, size=size, line_count=line_count(texts[path])))
    project.updated_at = utcnow()
    return len(texts)


def delete_orphan_blobs(db: Session) -> None:
    from ..models import AnalysisFile

    used = select(SourceFile.checksum).union(select(AnalysisFile.checksum))
    db.execute(delete(FileBlob).where(FileBlob.checksum.not_in(used)))
