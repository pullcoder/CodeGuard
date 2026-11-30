# 샘플 프로젝트

분석 기능 확인용 Python 코드입니다. **의도적으로 취약점·결함을 넣은 코드**이므로 실행하거나 배포하지 마세요.

| 파일 | 넣어 둔 문제 |
|---|---|
| `app/services/report.py` | pickle 역직렬화, /tmp 고정 경로, shell=True 명령 실행, f-string SQL, 0으로 나누기 |
| `app/services/billing.py` | TLS 검증 비활성화, 0으로 나누기 |
| `app/utils/crypto.py` | MD5, yaml.load, eval |
| `app/settings.py` | 하드코딩된 API 키 |
| `app/api/routes.py` | 모든 예외를 잡는 except |
| `app/main.py` | 디버그용 print |
| `requirements.txt` | 버전이 고정되지 않은 의존성 |
| `config/settings.yaml` | 디버그 모드, 하드코딩된 DB 비밀번호 |
| `Dockerfile` | 태그 없는 베이스 이미지, 검증 없는 원격 스크립트 실행 |

## ZIP 만들기 (Windows PowerShell)

`samples` 폴더에서 실행합니다.

```bash
Compress-Archive -Path payment-service -DestinationPath payment-service.zip -Force
```

만든 ZIP을 CodeGuard의 "ZIP 업로드"로 올리면 됩니다.
