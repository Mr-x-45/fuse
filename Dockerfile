FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# COOKIE_SECURE=1 assumes https (Render/Railway/Fly give you that). For plain-http local tests: -e COOKIE_SECURE=0
ENV HOST=0.0.0.0 PORT=8000 COOKIE_SECURE=1 DRY_RUN=1 WORKSPACE=/data/workspace
EXPOSE 8000
CMD ["python", "server.py"]
