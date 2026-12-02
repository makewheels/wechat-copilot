#!/bin/bash
# 盯人提醒的启动壳：注入两层 Infisical 密钥后跑 alert.py
set -eu
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
cd /Users/mint/workspace/tools/wechat-vault
export WECHAT_ACCOUNT_ID=wxid_vizj1s0qmxl922
export WECHAT_DEVICE_ID=mac-mint-mac-mini
export WECHAT_VAULT_WINDOWS=/Users/mint/workspace/tools/wechat-vault/windows
exec sh deploy/run-mac.sh uv run python /Users/mint/workspace/tools/wechat-copilot/alert.py --interval 120