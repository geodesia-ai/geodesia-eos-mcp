---
name: eos-setup
description: Connect this assistant to the user's own Geodesia EOS server, or repair the connection. Use when the user wants to install, configure, move or test Geodesia EOS, when the EOS tools are missing, or when a tool answers not_configured, invalid_api_key or eos_unreachable. Do not use it to check answers (eos-verify does that).
---

# Connect Geodesia EOS

EOS runs on the user's server. This assistant reaches it through a small MCP server that needs two values.

| Value | What it is | Where it is |
|---|---|---|
| Address | Where EOS answers | `http://127.0.0.1:8791` on the machine of EOS, unless another port was chosen |
| Key | Starts with `eos_` | EOS: `~/geodesia-eos/secrets/application.key`. EOS Suite: `~/geodesia-eos-suite/eos/secrets/application.key` |

These are often confused with the key. Neither works here:
- the **licence token** (`glc_...`) of the email: it is only for the installation of EOS;
- the **password of the Geodesia website**: it opens the account with licences and orders.

## Rules

- **Never ask the user to paste a key in the chat, and never print, read aloud or `cat` a key file.** The user types it in the terminal or in the plugin settings, where it stays hidden. If a key ends up in the chat, tell the user to make a new one with `./eosctl new-key NAME application`.
- Do not write the key in the project, in a `.env` that git follows, or in a command line.

## 1. Find out what is there

Call `eos_status`. If it answers `ready: true`, the connection works: say so and stop. If the tool does not exist, go to step 2.

## 2. Ask the user where EOS is

Ask one question: is EOS on this machine, on another one, or not installed yet?

- **On this machine**: the address is `http://127.0.0.1:8791`.
- **On another machine**: EOS listens only on its own machine. The simplest safe way is an SSH tunnel that stays open, then the address is again `http://127.0.0.1:8791`:
  ```bash
  ssh -N -L 8791:127.0.0.1:8791 USER@SERVER
  ```
  A company can also put EOS behind its own HTTPS address. Do not suggest opening the port to the network without HTTPS.
- **Not installed**: EOS needs Linux and an NVIDIA GPU. Send the user to https://preview.geodesia.ai/free for a free month, and to the installation steps in that email.

## 3. Give the two values

**Claude Code, with the plugin.** The user types `/plugin configure geodesia-eos@geodesia`, writes the address and the key in the form, then `/reload-plugins` or a new start. The same command changes the values later.

**Claude Code or Codex, with the installer.** Ask the user to run this in their own terminal, not through you, because it asks for the key:
```bash
curl -fsSL https://raw.githubusercontent.com/geodesia-ai/geodesia-eos-mcp/main/install.sh | bash
```
It asks the address and the key, tries them, saves them in `~/.config/geodesia-eos/config.json` (readable only by the user), connects Claude Code and Codex, and copies the skills. To change the values later:
```bash
python3 ~/.geodesia-eos-mcp/server/eos_mcp.py setup
```

**Other clients** (Claude Desktop, Cursor, VS Code, Windsurf). Run the same installer. At the end it prints the block to paste in the MCP settings of the client. The block holds no key.

**ChatGPT.** It reaches only servers on the internet or behind an OpenAI Secure MCP Tunnel. After the installer, follow *ChatGPT* in the README of the repository.

## 4. Try it

The assistant must start again to see the new tools. Then call `eos_status`, and check one answer that is true and one that is false:

- question *What is the maximum pressure of the X200 pump?*, document *The maximum pressure of the X200 pump is 5 bar.*
- answer *The maximum pressure of the X200 pump is 5 bar.* → `can_be_given_as_verified: true`
- answer *The maximum pressure of the X200 pump is 9 bar.* → `can_be_given_as_verified: false`

From the terminal, `python3 ~/.geodesia-eos-mcp/server/eos_mcp.py check` does the same.

## When it does not work

| Error | Meaning | What to do |
|---|---|---|
| `not_configured` | Address or key missing | Step 3 |
| `eos_unreachable` | Nothing answers there | On the machine of EOS: `cd ~/geodesia-eos && ./eosctl status`. If EOS is off: `./eosctl start`, it takes some minutes. If EOS is on another machine: is the tunnel open? |
| `invalid_api_key` | EOS does not know the key | Copy it again from `secrets/application.key`. After `new-key`, EOS must stop and start |
| `scope_not_allowed` | The key has another job | Checks need the application key, decisions the reviewer key, deletions the administrator key |
| `free_limit_reached` | The chats of the free month for today are used | They start again at 00:00 UTC |
| `not_ready` | EOS is still starting | Wait some minutes |
| `store_disabled` | That function is off on this server | It is a choice of who runs EOS. Say which function is missing |

To take everything away: `python3 ~/.geodesia-eos-mcp/server/eos_mcp.py remove`.
