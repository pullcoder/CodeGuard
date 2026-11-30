# 생성된 테스트를 실행하는 격리 이미지. 분석 대상 코드는 이 컨테이너 안에서만 실행된다.
# 실행 조건(워커가 지정): --network none, 읽기 전용 루트, nobody 사용자, 자원·시간 제한.
FROM python:3.12-slim
RUN pip install --no-cache-dir pytest==8.3.3 pytest-timeout==2.3.1 coverage==7.6.4
COPY runner.py /opt/codeguard/runner.py
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "/opt/codeguard/runner.py"]
