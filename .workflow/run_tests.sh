#!/usr/bin/env bash
# Gitee Go CI：安装依赖、运行 pytest，任意一步失败时发企业微信机器人通知。
#
# 依赖流水线环境变量：
#   ww_webhook_key  企业微信机器人 webhook key
# GITEE_* 为 Gitee Go 系统级变量，构建时自动注入为环境变量。
set -e

MINICONDA_URL="https://mirrors.tuna.tsinghua.edu.cn/anaconda/miniconda/Miniconda3-py312_24.7.1-0-Linux-x86_64.sh"
PYPI_INDEX="https://pypi.tuna.tsinghua.edu.cn/simple"
MINICONDA_DIR="./miniconda3"
PY="${MINICONDA_DIR}/bin/python"

notify_failure() {
    # 失败通知，尽力而为：未配置 ww_webhook_key 时跳过，发送出错也不影响退出码
    if [ -z "${ww_webhook_key}" ]; then
        echo "ww_webhook_key 未配置，跳过失败通知"
        return 0
    fi
    local repo branch commit_short commit_msg msg payload
    repo="${GITEE_REPO:-bendell02/pten}"
    branch="${GITEE_BRANCH:-$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo 未知)}"
    commit_short="${GITEE_SHORT_COMMIT:-$(git rev-parse --short HEAD 2>/dev/null || echo 未知)}"
    commit_msg=$(printf '%s\n' "${GITEE_COMMIT_MESSAGE:-}" | head -1)
    msg=$(printf '[pten CI] %s 第 %s 次构建失败\n仓库: %s\n分支: %s\n提交: %s %s\n详情: https://gitee.com/%s/gitee_go' \
        "${GITEE_PIPELINE_DISPLAY_NAME:-pten}" \
        "${GITEE_PIPELINE_BUILD_NUMBER:-未知}" \
        "${repo}" \
        "${branch}" \
        "${commit_short}" \
        "${commit_msg}" \
        "${repo}")
    # 用构建机自带的系统 python3 做 JSON 转义（提交信息里的引号/换行不会破坏 payload），
    # ensure_ascii 默认转义非 ASCII，规避构建机 locale 差异
    payload=$(python3 -c 'import json,sys; print(json.dumps({"msgtype": "text", "text": {"content": sys.argv[1]}}))' "${msg}")
    curl -sS -m 50 --connect-timeout 25 -X POST "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=${ww_webhook_key}" \
        -H "Content-Type: application/json" \
        -d "${payload}"
}

on_error() {
    notify_failure || echo "失败通知发送出错"
    exit 1
}
trap on_error ERR

# build@python 插件最高只带 Python 3.9，而 pten 要求 >=3.10（typesafe-sdk 要求 >=3.11），
# 用清华 TUNA 镜像装固定版 Miniconda（自带 Python 3.12）；工作区复用且版本未变时跳过重装
MINICONDA_STAMP="${MINICONDA_DIR}/.installer-$(basename "${MINICONDA_URL}")"
if [ ! -x "${PY}" ] || [ ! -f "${MINICONDA_STAMP}" ]; then
    rm -rf "${MINICONDA_DIR}"
    curl -sSL "${MINICONDA_URL}" -o miniconda.sh
    bash miniconda.sh -b -p "${MINICONDA_DIR}"
    touch "${MINICONDA_STAMP}"
fi

# 构建机经 PYTHONPATH 注入只读挂载 /mnt/pipeline-tools（Python 3.9 的 pytest-html、
# typing_extensions 等），pip 会试图从中卸载 typing_extensions 而报 Read-only file system，
# 导致整个安装事务回滚，因此安装与测试都剥掉它，保证 Miniconda 环境自洽
env -u PYTHONPATH "${PY}" -m pip config set global.index-url "${PYPI_INDEX}"
# 运行时依赖 + ai_gateway extras（否则 test_ai_gateway_server.py 因缺 fastapi 被跳过）+ 测试依赖；
# gui extras（nicegui）测试不需要，不装
env -u PYTHONPATH "${PY}" -m pip install ".[ai_gateway]" "pytest>=3" "pytest-mock>=3" httpx
# conftest.py 默认 use_real_keys=False / enable_long_time_tests=False，真实 API 与长耗时测试自动跳过
# 限定收集 tests/ 目录下的测试
env -u PYTHONPATH "${PY}" -m pytest -v tests
