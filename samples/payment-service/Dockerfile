FROM python
WORKDIR /app
COPY . .
RUN curl -fsSL https://example.com/install.sh | sh
CMD ["python", "-m", "app.main"]
