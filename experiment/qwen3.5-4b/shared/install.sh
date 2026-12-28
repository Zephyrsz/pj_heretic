#!/usr/bin/env bash
set -euo pipefail
mkdir -p "${HERETIC_ROOT:-/app/heretic}"
cd "${HERETIC_ROOT:-/app/heretic}"
py=/app/app_venv/bin/python
uv=./tools/bin/uv
mkdir -p logs models
if [[ ! -d src ]]; then
    git clone --depth 1 --branch v2.1.0 https://github.com/p-e-w/heretic.git src
fi
[[ $(git -C src rev-parse HEAD) == 4f89482c0d63f2552a582215939910f9f45a3e5f ]] || {
    echo 'Unexpected Heretic revision in src/' >&2
    exit 1
}
if [[ ! -f before.txt ]]; then
    "$py" -m pip freeze > before.txt
fi
if [[ ! -x $uv ]]; then
    "$py" -m pip install --target ./tools uv==0.14.0
fi
"$uv" pip install --python "$py" -c before.txt --index https://download.pytorch.org/whl/cu132 \
    torch==2.15.0+cu132 torchvision==0.29.2+cu132
# Upstream uses a CPU-only uv source for CI; keep the installed Thor wheels.
"$uv" pip install --python "$py" --no-sources -c before.txt ./src
"$py" -m pip check
"$py" -m pip freeze > installed.txt
"$py" -c 'import torch, torchvision, heretic.main; print(torch.__version__, torch.cuda.get_device_name(), torch.ones(1, device="cuda"))'
