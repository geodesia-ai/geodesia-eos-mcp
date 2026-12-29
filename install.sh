#!/bin/bash
# Connects Claude Code, Codex and other MCP clients to your own Geodesia EOS:   curl -fsSL https://raw.githubusercontent.com/geodesia-ai/geodesia-eos-mcp/main/install.sh | bash
# It copies the server to ~/.geodesia-eos-mcp and the skills to the folders of the assistants found here, then asks the address and the key of your EOS. No root, no packages.
set -euo pipefail; umask 077
main() {
  D=$HOME/.geodesia-eos-mcp; SRC=${EOS_MCP_SOURCE:-https://github.com/geodesia-ai/geodesia-eos-mcp/archive/refs/heads/main.tar.gz}
  for x in curl tar python3; do command -v $x >/dev/null || { echo "$x is missing"; exit 1; }; done
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || { echo "Python 3.9 or newer is needed"; exit 1; }
  T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; curl -fsSL "$SRC" | tar xz -C "$T" --strip-components=1; P=$T/plugins/geodesia-eos; python3 -I -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$P/server/eos_mcp.py"
  mkdir -p "$D"; rm -rf "$D/server" "$D/skills"; cp -r "$P/server" "$P/skills" "$D/"
  copy() { mkdir -p "$1"; for s in "$D"/skills/*; do rm -rf "${1:?}/${s##*/}"; cp -r "$s" "$1/"; done; echo "Skills copied to $1"; }
  if command -v claude >/dev/null || [ -d "$HOME/.claude" ]; then copy "$HOME/.claude/skills"; fi
  if command -v codex >/dev/null || [ -d "$HOME/.codex" ]; then copy "$HOME/.agents/skills"; fi
  if [ "${EOS_API_KEY:-}" ]; then python3 "$D/server/eos_mcp.py" setup --yes; else python3 "$D/server/eos_mcp.py" setup < /dev/tty; fi
}
main "$@"
