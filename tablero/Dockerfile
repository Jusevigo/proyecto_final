FROM python:3.11-slim

WORKDIR /app

RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install --timeout 30 --retries 2 \
    streamlit==1.67.0 pandas==2.3.3

COPY app.py ./app.py

EXPOSE 8501

CMD ["python", "-m", "streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]
