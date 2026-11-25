#!/usr/bin/env python3
"""PreToolUse guard that enforces per-agent rules for the worker agents in .claude/agents/.

Claude Code passes the hook a JSON payload on stdin. `agent_id` is present only when
a subagent makes the tool call, and `agent_type` holds that agent's name. Calls from
the main session (the orchestrator) pass through untouched; their limits live in
.claude/settings.json permissions.

Rules for every subagent:
  - no git commands that change state (commit, push, add, reset, checkout, ...)
  - no remote or deploy tools (ssh, scp, rsync, hcloud, docker -H/context, ...)
  - no reading .env files (secrets); .env.example is fine
  - no edits to project decisions: CLAUDE.md, GLOSSARY.md, docs/adr/, .claude/
Per agent:
  - scout, reviewer: read-only. Edit/Write are already absent from their tools,
    and here Bash commands that write files or change state are blocked as well
    (best effort)
  - test-writer: Edit/Write only on test files
  - site-builder: Edit/Write only under templates/, static/ or locale/

The Bash checks are pattern-based and best effort: they catch the normal ways of
doing these things, not a deliberate workaround. Edit/Write path rules are exact.
"""
import json
import os
import re
import sys

# --- patterns ---------------------------------------------------------------

GIT_MUTATING = re.compile(
    r"\bgit\s+(?:-C\s+\S+\s+|-c\s+\S+\s+)*"
    r"(commit|push|pull|fetch|add|rm|mv|reset|rebase|merge|cherry-pick|revert|tag|stash|"
    r"clean|checkout|switch|restore|am|apply|worktree|config|remote|init|gc|"
    r"filter-branch|filter-repo|update-ref|notes|branch\s+-[dDmMcC])\b"
)
REMOTE_OR_DEPLOY = re.compile(
    r"(^|[\s;&|(`])(ssh|scp|sftp|rsync|hcloud|kubectl|terraform|ansible|ansible-playbook|"
    r"fly|flyctl|caprover|coolify)(\s|$)"
    r"|\bdocker\s+(-H|--host|context)\b|\bDOCKER_HOST="
)
ENV_FILE = re.compile(r"(?<![\w./-])(?:\S*/)?\.env(\.[\w-]+)?(?![\w-])")

# Commands that write files or change state, blocked for read-only agents.
READONLY_VIOLATIONS = [
    (re.compile(r"(^|[\s;&|(`])(rm|rmdir|mv|cp|mkdir|touch|chmod|chown|ln|tee|truncate|dd|install|patch)(\s|$)"),
     "file-changing command"),
    (re.compile(r"\bsed\b[^|;&]*\s-i"), "in-place sed"),
    (re.compile(r"\bperl\b[^|;&]*\s-[a-z]*i"), "in-place perl"),
    (re.compile(r"(?<![0-9&=<>-])>>?(?!&|\s*/dev/null)"), "output redirection to a file"),
    (re.compile(r"\b(pip3?|uv|poetry|pipx|npm|pnpm|yarn|npx|apt|apt-get|brew)\s+(install|add|remove|uninstall|sync|update|upgrade|i)\b"),
     "package install/remove"),
    (re.compile(r"manage\.py\s+(migrate|makemigrations|loaddata|flush|createsuperuser|collectstatic|shell|dbshell|squashmigrations|compilemessages|makemessages)\b"),
     "state-changing manage.py command"),
    (re.compile(r"\b(psql|dropdb|createdb|pg_restore)\b"), "direct database access"),
]
DOCKER_COMPOSE = re.compile(r"\bdocker(?:-|\s+)compose\b(?:\s+-\S+(?:\s+\S+)?)*\s+(\w+)")

# --- path rules -------------------------------------------------------------

PROTECTED_PATHS = re.compile(r"^(CLAUDE\.md|GLOSSARY\.md|GLOSSARY-MAP\.md|docs/adr/|\.claude/)")


def is_test_path(rel):
    name = os.path.basename(rel)
    return (
        "/tests/" in f"/{rel}"
        or name.startswith("test_") and name.endswith(".py")
        or name.endswith("_test.py")
        or name == "conftest.py"
        or "/fixtures/" in f"/{rel}"
    )


def is_site_path(rel):
    padded = f"/{rel}"
    return any(seg in padded for seg in ("/templates/", "/static/", "/locale/"))


def project_relative(path, cwd):
    """Path relative to the project root; a worktree's own root counts as the project root."""
    root = os.environ.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd()
    abs_path = os.path.normpath(os.path.join(cwd or root, path))
    m = re.search(r"/\.claude/worktrees/[^/]+/(.*)$", abs_path)
    if m:
        return m.group(1)
    rel = os.path.relpath(abs_path, root)
    return rel


# --- decision ---------------------------------------------------------------

def deny(reason):
    json.dump({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": f"[agent_guard] {reason}",
        }
    }, sys.stdout)
    sys.exit(0)


def check_bash(agent, cmd):
    if GIT_MUTATING.search(cmd):
        deny("Worker agents may not run git commands that change state (commit, add, push, checkout, ...). "
             "Leave the changes in the working tree; the orchestrator commits.")
    if REMOTE_OR_DEPLOY.search(cmd):
        deny("Worker agents may not use remote, server or deploy tools. Deploys are manual.")
    for m in ENV_FILE.finditer(cmd):
        if "example" not in m.group(0):
            deny("Worker agents may not read .env files (secrets). Use .env.example for the variable names.")

    if agent in ("scout", "reviewer"):
        for pattern, label in READONLY_VIOLATIONS:
            if pattern.search(cmd):
                deny(f"The {agent} agent is read-only; blocked {label}. "
                     "If this was a false positive (e.g. a '>' inside a search pattern), rephrase the command.")
        m = DOCKER_COMPOSE.search(cmd)
        if m:
            sub = m.group(1)
            allowed = {"ps", "logs", "config", "images", "top"}
            if agent == "reviewer":
                allowed |= {"run", "exec"}  # running the test suite in a container
            if sub not in allowed:
                deny(f"The {agent} agent may not run 'docker compose {sub}'.")


def check_file_write(agent, rel):
    if rel.startswith(".."):
        deny(f"Worker agents may only edit files inside the project (got {rel}).")
    if PROTECTED_PATHS.match(rel):
        deny(f"{rel} records project decisions (glossary, ADRs, agent setup). Only the orchestrator and the "
             "human change these; report the needed change instead.")
    if agent in ("scout", "reviewer"):
        deny(f"The {agent} agent is read-only.")
    if agent == "test-writer" and not is_test_path(rel):
        deny(f"The test-writer may only edit test files (tests/, test_*.py, conftest.py, fixtures/); got {rel}. "
             "If application code is wrong, leave a failing test and report it.")
    if agent == "site-builder" and not is_site_path(rel):
        deny(f"The site-builder may only edit templates/, static/ and locale/ files; got {rel}. "
             "Report needed model/view changes as a follow-up for the implementer.")


def check_file_read(rel):
    name = os.path.basename(rel)
    if re.fullmatch(r"\.env(\..+)?", name) and "example" not in name:
        deny("Worker agents may not read .env files (secrets). Use .env.example for the variable names.")


def main():
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return
    if not data.get("agent_id"):
        return  # main session (orchestrator): not restricted by this hook
    agent = data.get("agent_type") or ""
    tool = data.get("tool_name") or ""
    tin = data.get("tool_input") or {}
    cwd = data.get("cwd")

    if tool == "Bash":
        check_bash(agent, tin.get("command") or "")
    elif tool in ("Edit", "Write", "NotebookEdit", "MultiEdit"):
        path = tin.get("file_path") or tin.get("notebook_path")
        if path:
            check_file_write(agent, project_relative(path, cwd))
    elif tool == "Read":
        path = tin.get("file_path")
        if path:
            check_file_read(project_relative(path, cwd))


if __name__ == "__main__":
    main()
