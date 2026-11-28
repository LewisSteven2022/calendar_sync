FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml /app/pyproject.toml
COPY src /app/src
RUN pip install --no-cache-dir .
EXPOSE 8080
ENV HOST=0.0.0.0
ENV PORT=8080
CMD ["python", "-m", "calbridge"]
