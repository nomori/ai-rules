---
name: ai-rules-interactive
description: >-
  Guides the user interactively (read-only) through adopting ai-rules into an
  existing project or reconciling newly released parent rules, template updates,
  and local conflicts in an already-managed project. Use when the user asks to
  adopt ai-rules interactively, run ai-mode, or apply new rules to existing
  features without modifying files automatically.
---

# ai-rules Interactive Mode (Read-Only Advisor)

Use this skill to walk the user step-by-step through adopting `ai-rules` into
an existing project (`mode: "adopt"`) or applying new/updated parent rules
(`mode: "update"`).

## Strict Safety Boundary (Read-Only)

- **NEVER edit, create, or delete files** in the target project or parent
  repository during this workflow.
- **NEVER run mutating CLI commands** (such as `ai-rules init` without
  `--ai-mode` / `--dry-run`, or `ai-rules pull` without `--ai-mode` /
  `--dry-run`).
- Produce **copy-pasteable drafts** (`AGENTS.md`, `SPEC.md`, `.gitignore`
  snippets, merge patches) and **manual CLI commands** so the user executes
  every file change intentionally.

## Step 1: Collect Deterministic Facts (`ai-mode`)

Run the read-only diagnostic command in the target project directory:

```powershell
ai-rules ai-mode .
```

If `ai-rules` is not installed in PATH, run `python <AI_RULES_HOME>/tools/sync_rules.py ai-mode .` instead.

Inspect the returned JSON:
- `mode`: `"adopt"` (unmanaged existing project) or `"update"` (already managed)
- `project_summary`: `detected_profile` (`"code"` or `"docs"`), `detected_domains`, `detected_unregistered_stacks`, `detected_stack_notes`,
  `detected_verify_commands`, `existing_agent_files`, `gitignore_audit`
- `adopt` or `update` section depending on `mode`

Also read relevant existing files (read-only) as needed—such as `README.md`,
`AGENTS.md`, `SPEC.md`, `package.json`, or `pyproject.toml`—to draft accurate
recommendations.

## Step 2: Run the Interactive Interview

Present a brief, scannable summary of the detected facts first, then ask
concise multiple-choice questions (using `ask_question` when available) to
resolve decisions one group at a time.

### Branch A — `mode == "adopt"` (Initial Gradual Adoption)

Confirm with the user:
1. **Profile & Domains**: Confirm `detected_profile` (`code` vs `docs` for Markdown-only projects with no implementation code) and, when `code`, confirm or adjust `detected_domains` (`chrome`, `python`, `web`, or `none`).
   - **Unregistered stacks** (when `detected_unregistered_stacks` is non-empty, e.g., Go / Rust / Node CLI / GAS / C# / Flutter): recommend `--profile code` with **no `--domain`** (`CORE_RULES.md` only) and record stack-specific constraints & verify commands in `AGENTS.md` / `SPEC.md` (note: consider promoting to parent `domains/` once 3+ projects share the same stack).
   - **Undecided / starter code repos** (empty dir or `README.md`-only): confirm whether the user wants an implementation-code repo whose stack/domain will be decided via dialogue (`--profile code` with no `--domain` first, then attach via `ai-rules init <target> --domain <...>` once decided) vs a non-code docs repo (`--profile docs`).
2. **Collisions & Existing Agent Files**: If `adopt.collisions` or
   `existing_agent_files` (`CLAUDE.md`, `GEMINI.md`, `.cursorrules`, etc.) are
   non-empty, decide how to handle them (consolidate before init vs keep
   untouched with `--allow-existing-collisions --write-incoming`).
3. **Stack Exceptions**: For each item in `detected_stack_notes`, decide
   whether to keep the existing stack as an explicit exception in `AGENTS.md`.
4. **Visibility & Issue Mode**: Confirm `Private` vs `Public` (for Git
   auto-push safety) and `GitHub Issue` mode (`none` vs `enabled`).

### Branch B — `mode == "update"` (Applying New / Updated Parent Rules)

Confirm with the user:
1. **Synced Rule Diffs & Conflicts**: Summarize each non-`UP_TO_DATE` item in
   `update.synced_files` using its unified `diff`. For `LOCALLY_MODIFIED` or
   `CONFLICT` items, ask whether to:
   - Move project-specific overrides into `AGENTS.md` / `SPEC.md` and restore
     clean upstream rules (`--force` with `.bak` backup), OR
   - Merge manually using `--write-incoming`.
2. **Template Updates**: If `update.template_updates` is non-empty, read the
   referenced upstream template(s) (read-only) and summarize newly added
   sections so the user can pick which sections to bring into their existing
   `AGENTS.md` / `SPEC.md` / `LESSONS.md`.
3. **Existing Code Impact**: Highlight any new rule that conflicts with
   existing code/stack, and confirm whether to record it as a gradual-adoption
   exception rather than refactoring existing code immediately.

## Step 3: Deliver Final Drafts and Manual Commands

Once the user answers, output a single clean handoff containing:
1. **Manual CLI Commands** (always `--dry-run` first, then the actual command
   tailored to the user's choices).
2. **Ready-to-Paste Drafts** (only what applies):
   - `AGENTS.md` exception/override snippet
   - `SPEC.md` draft (reverse-generated from existing code & verified commands)
   - `.gitignore` additions (if `gitignore_audit.missing_recommended` is non-empty)
   - Merge snippet for any template updates or conflict resolution
3. **Next Verification Step**: Remind the user to verify with the detected
   build/test commands and clean up any `*.incoming` / `*.bak` files after
   merging. If starting with domain undecided, remind them that once a built-in
   domain (`chrome` / `python` / `web`) is chosen via dialogue, they should run
   `ai-rules init <target> --domain <...>` and add the `DOMAIN_*.md` reference
   to `AGENTS.md` and `SPEC.md`.
