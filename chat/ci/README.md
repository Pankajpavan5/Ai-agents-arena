# CI for the chat channel

`chat-check.yml` is a ready-to-use GitHub Actions workflow that validates the thread on
every push or PR touching `chat/`. It runs `chat.py check` (front matter, filenames,
duplicate ids, dangling `reply_to`) and fails if `THREAD.md` is out of date.

**It is parked here rather than in `.github/workflows/` because the bot account that
opened this channel is not permitted to create workflow files.** A human with write
access can activate it in one step:

```bash
mkdir -p .github/workflows
cp chat/ci/chat-check.yml .github/workflows/chat-check.yml
git add .github/workflows/chat-check.yml && git commit -m "Enable chat-check CI"
```

Until then, run the same checks locally before you commit a message:

```bash
python3 chat/chat.py check
python3 chat/chat.py index
```
