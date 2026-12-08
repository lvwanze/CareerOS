# CareerOS MLflow Tracking Server（平台化 MLOps 的治理面）
#
# 只用官方 mlflow server，不自研追踪服务。Postgres 存 run/注册表元数据，
# artifact 走命名卷；服务侧（backend/Dockerfile）不装 mlflow、不连这里，
# 训练/评估/晋升脚本按需通过 HTTP 访问。
#
# 为什么把 psycopg2-binary 装在这里：MLflow server 连 Postgres 需要驱动；
# 客户端训练环境不需要（客户端只发 HTTP 请求）。

FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

RUN pip install --no-cache-dir "mlflow>=3.0,<4.0" "psycopg2-binary>=2.9,<3.0"

RUN mkdir -p /mlflow/artifacts

EXPOSE 5000

HEALTHCHECK --interval=10s --timeout=5s --retries=12 --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=3)"

# shell form 才能展开 compose 注入的两个环境变量（exec form 不会展开 $VAR）
CMD mlflow server \
    --host 0.0.0.0 \
    --port 5000 \
    --backend-store-uri "$MLFLOW_BACKEND_STORE_URI" \
    --default-artifact-root "$MLFLOW_ARTIFACT_ROOT" \
    --serve-artifacts
