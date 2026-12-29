# Geodesia EOS for Claude Code, Codex, ChatGPT and other assistants

[Geodesia EOS](https://www.geodesia.ai) checks every sentence of an AI answer against your documents, on your own server. This repository connects it to your assistant:

- an **MCP server** with the calls of EOS, in one Python file with no packages to install;
- four **skills** (`SKILL.md`) that teach the assistant when and how to use it.

You need a running EOS, version 1.14 or later. EOS alone judges: when it does not answer, the outcome is *not verified*, never *verified*.

## The two values it asks for

| Value | What it is |
|---|---|
| **Address of your EOS** | `http://127.0.0.1:8791` on the machine where EOS runs |
| **Key of your EOS** | Starts with `eos_`. EOS: `~/geodesia-eos/secrets/application.key`. EOS Suite: `~/geodesia-eos-suite/eos/secrets/application.key` |

The key is not the licence token of the email (`glc_...`) and not the password of the Geodesia website.

EOS on another machine? Open a tunnel and keep the same address: `ssh -N -L 8791:127.0.0.1:8791 USER@SERVER`

## Install

You need Linux or macOS with Python 3.9 or newer. Choose one way, not both.

### Claude Code, as a plugin

```bash
claude plugin marketplace add geodesia-ai/geodesia-eos-mcp
claude plugin install geodesia-eos@geodesia
```

Then, in Claude Code, `/plugin configure geodesia-eos@geodesia`: it asks the address and the key, and keeps the key in its credential store. The same command changes them later.

### Claude Code, Codex and other clients, with one command

```bash
curl -fsSL https://raw.githubusercontent.com/geodesia-ai/geodesia-eos-mcp/main/install.sh | bash
```

It asks the address and the key, tries them, connects the assistants it finds, copies the skills, and prints the block for Claude Desktop, Cursor, VS Code and Windsurf. The settings stay in `~/.config/geodesia-eos/config.json`, readable only by you.

```bash
python3 ~/.geodesia-eos-mcp/server/eos_mcp.py setup     # change the address or the key
python3 ~/.geodesia-eos-mcp/server/eos_mcp.py check     # one true and one false answer
python3 ~/.geodesia-eos-mcp/server/eos_mcp.py remove    # take settings and connections away
```

### ChatGPT

ChatGPT runs on the servers of OpenAI, so it cannot see your machine. OpenAI gives a [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) for this: your machine opens the connection, and no port is open to the internet. Your ChatGPT workspace must allow custom MCP servers.

1. Run the command above on the machine that reaches EOS.
2. In the [tunnel settings](https://platform.openai.com/settings/organization/tunnels) of OpenAI create a tunnel for your workspace and download `tunnel-client`.
3. Start it from an empty folder: the assistant can load files only from there.
   ```bash
   mkdir -p ~/eos-chatgpt && cd ~/eos-chatgpt
   export CONTROL_PLANE_API_KEY="sk-..."
   tunnel-client init --sample sample_mcp_stdio_local --profile geodesia-eos \
     --tunnel-id tunnel_... --mcp-command "python3 $HOME/.geodesia-eos-mcp/server/eos_mcp.py"
   tunnel-client run --profile geodesia-eos
   ```
4. In [ChatGPT plugins](https://chatgpt.com/plugins): plus button, *Add custom MCP server*, *Tunnel*, your tunnel, *No authentication*, *Create as a plugin*. In a chat type `@` and choose it.

Whoever can use that tunnel can use your EOS with your key. Do not add the reviewer and administrator keys on this machine.

## Use

Ask in your own words:

> Answer from the files in `contracts/` and check the answer with EOS before you show it to me.

> Load the manuals in `docs/` in EOS and tell me where they disagree.

> Before you send that order, check with EOS that quantity, price and address are the ones of the quote.

| Skill | For |
|---|---|
| [eos-setup](plugins/geodesia-eos/skills/eos-setup/SKILL.md) | Connect EOS, repair the connection |
| [eos-verify](plugins/geodesia-eos/skills/eos-verify/SKILL.md) | Check answers and reports, and the values of an action |
| [eos-knowledge](plugins/geodesia-eos/skills/eos-knowledge/SKILL.md) | Load documents, conflicts, receipts, decisions |
| [eos-integrate](plugins/geodesia-eos/skills/eos-integrate/SKILL.md) | Build your own integration or MCP server, with the [API reference](plugins/geodesia-eos/skills/eos-integrate/references/api.md) |

## Tools

| Tools | For |
|---|---|
| `check_context`, `check_answer`, `check_many`, `correct_prompt`, `check_online` | Check |
| `load_documents`, `list_documents`, `document_tables`, `find_facts` | Documents |
| `get_evaluation`, `reassess`, `get_receipt`, `verify_receipt`, `send_feedback` | Past checks and receipts |
| `list_conflicts`, `list_proposals`, `get_proposal`, `reviews_due`, `list_recalls`, `knowledge_history` | Knowledge |
| `eos_status` | Is EOS on, limits, chats left in the free month |
| `review_proposal` | Only with the reviewer key |
| `revert_knowledge`, `delete_evaluations`, `delete_knowledge` | Only with the administrator key, and only after your yes |
| `calibrate`, `list_certificates` | Only with a calibration key (`EOS_CALIBRATION_KEY`), which the standard installation does not have |

## What leaves your machine

- This server talks only to the address you gave. It sends nothing to Geodesia and has no telemetry.
- Your assistant is another thing: what it reads, your documents included, goes to the company that runs its model, as in every chat with it.
- `check_online` makes EOS look on the web. It works only if the operator of EOS switched it on, and the assistant must ask you first.
- Files are loaded only from the project folder (`EOS_FILES_DIR` to choose another), never hidden ones, only `.pdf .html .md .txt`.

## Settings

The environment comes before the saved file: `EOS_URL`, `EOS_API_KEY`, `EOS_APPLICATION`, `EOS_REVIEW_KEY`, `EOS_ADMIN_KEY`, `EOS_CALIBRATION_KEY`, `EOS_FILES_DIR`, `EOS_TIMEOUT` (seconds, 100).

## Tests

`python3 tests/test_server.py`, without network and without EOS. Tried with Claude Code 2.1, Codex and EOS 1.15 on Linux.

Licence: Apache 2.0. The names of the assistants belong to their owners.
