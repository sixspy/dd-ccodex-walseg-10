FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Vue 3 全量构建（含模板编译器）已随仓库提交在 static/assets/vendor/，
# 构建期不再依赖外网拉取 unpkg；COPY . . 会把它一并装入镜像。
COPY . .
ENV WALSEG_DB=/data/walseg.sqlite
ENV WALSEG_FIXTURES=/app/fixtures
ENV PYTHONPATH=/app/backend
EXPOSE 15411
CMD ["uvicorn", "walseg.app:app", "--host", "0.0.0.0", "--port", "15411"]
