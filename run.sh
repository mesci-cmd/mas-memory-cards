#!/usr/bin/env bash
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
: "${UPSTREAM:?Set UPSTREAM to the ljs11111 checkout}"
: "${CURRENT_RUN:?Set CURRENT_RUN to a completed 134-task current archive}"
: "${CARD_RUN:?Set CARD_RUN to a separate writable run directory}"
: "${TEAM_TOKENIZER:?Set TEAM_TOKENIZER to the Qwen tokenizer directory}"
export CURRENT_RUN=$(realpath "$CURRENT_RUN")
export CARD_RUN=$(realpath -m "$CARD_RUN")
export TEAM_TOKENIZER=$(realpath "$TEAM_TOKENIZER")
cd "$UPSTREAM"
export PYTHONPATH="$PWD:$PWD/external/CoEvolve:${PYTHONPATH:-}"
case "${1:-}" in
    freeze|none|flow|step|repair) python "$here/fixed134.py" "$1" ;;
    joint) python "$here/joint134.py" joint ;;
    analyze) python "$here/analyze.py" "$CARD_RUN" ;;
    *) echo "Usage: bash run.sh {freeze|none|flow|step|repair|joint|analyze}" >&2; exit 2 ;;
esac
