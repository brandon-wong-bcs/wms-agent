---
description: Write docs/HANDOFF.md so a fresh session can continue this work
argument-hint: [optional focus or next goal]
---

Write a handoff so a fresh Claude Code session can continue this work with zero prior context. Save it to `docs/HANDOFF.md` (overwrite the existing file; it is gitignored, so do not commit it). Extra focus from the user: $ARGUMENTS

## Before writing
- Run `git status`, `git diff --stat` and `git log --oneline -5`. Use them to reflect uncommitted work and to get the last commit hash.
- Read the current `docs/HANDOFF.md`, if it exists, so you carry over anything still true and drop anything now done.
- Check `docs/improvement_plan.md` to name the current phase and plan item.
- Verify claims with real commands where you can. If a check could not complete (for example a Groq 429 tokens-per-day error), say so plainly instead of implying it passed.

## What goes in the file
Keep it under 80 lines. In-flight state only. Do not repeat anything that lives in `CLAUDE.md` (architecture, conventions, run commands, working style, env var names) or in `docs/progress_*.md` (the log of what was built and why). Point to those files in one line instead.

Use exactly this structure:

1. **Header line**: `# WMS Agent handoff (YYYY-MM-DD, commit <hash>)` and one line with the current plan item (for example "Phase 3, item 3.1").
2. **Goal**: 2 lines at most.
3. **Next steps**: ordered and concrete. The first one must be small enough to start immediately. Say which steps need a decision from the user first.
4. **Current state**: done and verified, half-done, broken. Name exact files and functions. List uncommitted files from `git status`. Do not paste raw git output.
5. **Decisions made**: choices settled this session and why, so they are not reopened.
6. **Dead ends**: what was tried and failed, and the reason.
7. **Open questions and risks**: things the user still has to decide.
8. **Task-specific gotchas**: only new ones from this session. Lasting gotchas belong in `CLAUDE.md`; if you found one, tell the user it should be added there rather than adding it here.
9. **Resume prompt**: a short block the user can paste into the new session. It must tell the new session to read `CLAUDE.md`, `docs/HANDOFF.md` and `docs/improvement_plan.md`, run `git status`, confirm the state matches, and start with the first next step.

## Rules
- Be specific: paths, line numbers, command lines, error messages. No vague summaries.
- Only include what a new session cannot get by reading the code or `git log`.
- Do not paste large code blocks. Reference file paths and line ranges.
- Never print values from `.env`. Variable names are fine.
- Do not run `git commit` or any other git write command. The user commits their own changes; if commits are due, list suggested commit messages in Next steps.
- If the existing handoff contradicts the code or git state, trust the code and git state, and note what changed.
- After saving, print the resume prompt in the chat as well, so the user can copy it directly.