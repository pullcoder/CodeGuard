# 생성된 테스트를 실행하는 격리 이미지. 분석 대상 코드는 이 컨테이너 안에서만 실행된다.
# 실행 조건(워커가 지정): --network none, 읽기 전용 루트, nobody 사용자, 자원·시간 제한.
# Python: pytest + coverage / JavaScript·TypeScript: Jest + Babel (버전 고정, package-lock.json)
FROM node:22.11.0-slim AS js
WORKDIR /opt/codeguard/js
COPY js/package.json js/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund && npm cache clean --force
COPY js/*.js ./

FROM python:3.12-slim
RUN pip install --no-cache-dir pytest==8.3.3 pytest-timeout==2.3.1 coverage==7.6.4
COPY --from=js /usr/local/bin/node /usr/local/bin/node
COPY --from=js /opt/codeguard/js /opt/codeguard/js
COPY runner.py /opt/codeguard/runner.py
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "/opt/codeguard/runner.py"]
