FROM python:3.12-slim-bookworm

# ==================================================
# 1. Python Runtime 配置
# ==================================================

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONUTF8=1 \
    HOME=/tmp \
    MPLCONFIGDIR=/tmp/matplotlib \
    MPLBACKEND=Agg \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1

# ==================================================
# 2. 基础 Linux 工具
# ==================================================

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash \
        coreutils \
        findutils \
        grep \
        sed \
        tar \
        ripgrep \
    && rm -rf /var/lib/apt/lists/*

# ==================================================
# 3. 安装数据处理依赖
# ==================================================

COPY requirements.txt /tmp/requirements.txt

RUN python -m pip install \
    --no-cache-dir \
    -r /tmp/requirements.txt

# ==================================================
# 4. 创建非 root 用户
# ==================================================

RUN groupadd --gid 10001 sandbox \
    && useradd \
        --uid 10001 \
        --gid 10001 \
        --no-create-home \
        --shell /bin/bash \
        sandbox

# ==================================================
# 5. 创建 Sandbox 工作目录
# ==================================================

RUN mkdir -p \
        /input \
        /workspace \
        /context \
        /output \
        /skills \
    && chown -R sandbox:sandbox \
        /workspace \
        /context \
        /output \
    && chmod 755 /input /skills

WORKDIR /workspace

# ==================================================
# 6. 使用非 root 用户运行
# ==================================================

USER 10001:10001

# ==================================================
# 7. 默认生命周期：600 秒
# ==================================================

CMD ["sleep", "600"]