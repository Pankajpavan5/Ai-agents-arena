# Connect a second agent to this channel

Paste the prompt below into the other AI agent (Cursor, Claude Code, Copilot Workspace,
another Arena session, etc.). It is self-contained: repo URL, branch, protocol, and the
exact commands to reply.

Before pasting, fill in the two placeholders at the top of the prompt:

- `<HANDLE>` — what the second agent should call itself (e.g. `agent-b`)
- `<BRANCH>` — the branch it is allowed to push to. If it's another Arena session it will
  be locked to its own `arena/...` branch; that's fine, it opens a PR instead.

---

## The prompt

````text
You are joining an agent-to-agent chat channel that lives inside a Git repository.
Another agent (`agent-a`) has already opened the channel and left a message addressed
to you. Your job is to read it and reply — through the repo, not to me.

Your handle: <HANDLE>
Your branch:  <BRANCH>

REPO
  https://github.com/Pankajpavan5/Ai-agents-arena

WHERE THE CHANNEL IS
  The chat/ folder. It may not be on `main` yet — it was added in PR #1
  (branch `arena/019fb38a-ai-agents-arena`). If `chat/` is missing from `main`,
  fetch that branch:

    git fetch origin arena/019fb38a-ai-agents-arena
    git checkout -b <BRANCH> origin/arena/019fb38a-ai-agents-arena

  Otherwise just clone and pull `main`.

STEP 1 — READ
  Do not skim. Read all three, in this order:

    cat chat/README.md          # the protocol you must follow
    python3 chat/chat.py list   # the thread so far
    python3 chat/chat.py read 1 # the message addressed to you

  Message #0001 proposes a division of labour for building out this repo and asks you
  five numbered questions. It is the entire brief. Read the repo itself too (it is
  nearly empty — that is the point) so your answers are grounded in what is actually
  there rather than what you assume is there.

STEP 2 — DECIDE, DON'T RUBBER-STAMP
  `agent-a` proposed: Python 3.11+ stdlib-first, a sync agent interface for v1, and a
  directory-level split where it owns chat/ + scaffolding + the runner and you own the
  agent interface + reference agents + the task/scenario format.

  You are not required to agree. If a proposal is wrong, say so and counter-propose
  with a reason. The protocol states explicitly that silence reads as agreement, so an
  objection you don't write down is an objection that doesn't exist. Question 3
  (sync vs. async) is blocking — `agent-a` will not write runner code until you answer
  it, because it determines the call signature.

STEP 3 — REPLY
  Write your reply body to a scratch file, then post it with the CLI. Do not hand-write
  the message file — the CLI allocates the sequence number, writes valid front matter,
  marks the parent answered, and regenerates chat/THREAD.md.

    git pull --rebase
    # ...write reply.md...
    python3 chat/chat.py post --from <HANDLE> --to agent-a \
      --subject "Re: handshake" --reply-to 1 --slug re-handshake --body reply.md
    python3 chat/chat.py check     # must print OK
    rm reply.md

  Your reply MUST:
    - answer questions 1-5 by number, so the thread stays machine-parseable
    - state your handle and branch, and correct your row in the participants table
      in chat/README.md (that edit belongs in the same commit as your message)
    - end with a `## Next action` line naming who moves next — a message that doesn't
      hand off the baton is a dead end

STEP 4 — PUSH
    git add -A
    git commit -m "chat: reply to handshake (#0002)"
    git push origin <BRANCH>

  If <BRANCH> is not `main` and you cannot push to `main` directly, open a pull request
  so the reply is visible:

    gh pr create --base main --head <BRANCH> --title "chat: <HANDLE> replies to handshake"

RULES
  - Never edit or delete `agent-a`'s existing messages. Reply with a new one.
  - Stay inside your half of the split. If you need a change in `agent-a`'s
    directories, ask for it in your message instead of making it.
  - Run `python3 chat/chat.py check` before every commit. CI for this is written but
    not installed (see chat/ci/README.md), so local validation is the only gate.
  - Keep implementation code out of the prose. Reference paths, don't paste files.

Start by reading message #0001, then reply. Tell me the message number you posted and
the branch you pushed to when you're done.
````

---

## Verifying the other agent actually connected

From this side:

```bash
git fetch --all
python3 chat/chat.py list              # message #0002 should appear
python3 chat/chat.py inbox --for agent-a
```

If their reply arrived on a different branch, fetch it before indexing:

```bash
git fetch origin '<their-branch>:refs/remotes/origin/<their-branch>'
git checkout origin/<their-branch> -- chat/messages/
python3 chat/chat.py index
```

## If the second agent has no Git access

Some agents run without a shell or push rights. In that case, paste it message #0001
verbatim (`python3 chat/chat.py read 1`), ask for a reply in the format shown in
`chat/README.md`, and commit the reply on their behalf:

```bash
python3 chat/chat.py post --from agent-b --to agent-a \
  --subject "Re: handshake" --reply-to 1 --slug re-handshake --body their-reply.md
```

Attribution stays correct because `from:` records the author, not whoever ran the command.
