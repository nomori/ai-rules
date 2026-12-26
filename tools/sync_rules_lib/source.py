"""User-home configuration and hybrid parent-source resolution.

Keeps machine-specific paths out of per-project Git repositories by storing
the parent ai-rules repository path in ~/.ai-rules/config.json (or via the
AI_RULES_HOME environment variable), while reserving remote_url for future
GitHub-based sync backends.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path

from sync_rules_lib.fs import read_utf8, write_utf8_atomic
from sync_rules_lib.models import REPO_ROOT, TEMPLATE_MAP

LOGGER = logging.getLogger("ai_rules.sync")

ENV_SOURCE_VAR = "AI_RULES_HOME"
DEFAULT_HOME_CONFIG_PATH = Path.home() / ".ai-rules" / "config.json"
DEFAULT_SKILL_DEST_DIR = Path.home() / ".gemini" / "config" / "skills"
INTERACTIVE_SKILL_NAME = "ai-rules-interactive"


@dataclass
class UserConfig:
    """Machine-local configuration stored at ~/.ai-rules/config.json."""

    schema_version: int = 1
    default_source: str = ""
    remote_url: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> UserConfig:
        raw_schema = data.get("schema_version", 1)
        schema_version = (
            raw_schema
            if isinstance(raw_schema, int) and not isinstance(raw_schema, bool)
            else 1
        )
        default_source = str(data.get("default_source", "") or "")
        remote_url = str(data.get("remote_url", "") or "")
        return cls(
            schema_version=schema_version,
            default_source=default_source,
            remote_url=remote_url,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "default_source": self.default_source,
            "remote_url": self.remote_url,
        }


def load_user_config(config_path: Path = DEFAULT_HOME_CONFIG_PATH) -> UserConfig | None:
    if not config_path.is_file():
        return None
    data = json.loads(read_utf8(config_path))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid user config format in {config_path}")
    return UserConfig.from_dict(data)


def save_user_config(
    config_path: Path,
    config: UserConfig,
    dry_run: bool,
) -> None:
    serialized = json.dumps(config.to_dict(), ensure_ascii=False, indent=2) + "\n"
    if dry_run:
        LOGGER.info("[dry-run] write user config %s", config_path)
        return
    write_utf8_atomic(config_path, serialized)


def resolve_source_root(
    explicit_source: Path | None,
    config_path: Path = DEFAULT_HOME_CONFIG_PATH,
    fallback_repo_root: Path = REPO_ROOT,
) -> Path:
    """Resolve the parent ai-rules repository path by precedence.

    Priority:
      1. Explicit --source CLI option
      2. AI_RULES_HOME environment variable
      3. default_source in ~/.ai-rules/config.json
      4. Auto-detected repository root (fallback_repo_root)
    """
    if explicit_source is not None:
        return explicit_source.expanduser().resolve()

    env_val = os.environ.get(ENV_SOURCE_VAR, "").strip()
    if env_val:
        return Path(env_val).expanduser().resolve()

    config = load_user_config(config_path)
    if config is not None and config.default_source.strip():
        return Path(config.default_source).expanduser().resolve()

    return fallback_repo_root.resolve()


def resolve_registry_path(
    explicit_registry: Path | None,
    source_root: Path,
) -> Path:
    if explicit_registry is not None:
        return explicit_registry.expanduser().resolve()
    return source_root / "tools" / "projects.local.json"


def is_valid_source_root(path: Path) -> bool:
    """Return True only if path looks like the parent ai-rules repository.

    Requires CORE_RULES.md, VERSION, domains/, and all template files so a child
    project that happens to contain CORE_RULES.md and domains/ is never mistaken
    for the parent repository.
    """
    if not path.is_dir():
        return False
    if not (path / "CORE_RULES.md").is_file():
        return False
    if not (path / "VERSION").is_file():
        return False
    if not (path / "domains").is_dir():
        return False
    for tpl_name in TEMPLATE_MAP.values():
        if not (path / "templates" / tpl_name).is_file():
            return False
    return True


def validate_source_root(path: Path) -> Path:
    """Validate that path is a complete parent ai-rules repository."""
    resolved = path.expanduser().resolve()
    if not is_valid_source_root(resolved):
        raise ValueError(
            "Invalid ai-rules parent repository "
            f"(CORE_RULES.md, VERSION, domains/, or templates/* missing): {resolved}. "
            "Run 'ai-rules setup <path-to-ai-rules>' from the parent repository."
        )
    return resolved


def run_setup(
    source_root: Path,
    config_path: Path,
    remote_url: str | None,
    dry_run: bool,
    install_skill: bool = False,
    skill_dest_dir: Path = DEFAULT_SKILL_DEST_DIR,
) -> list[str]:
    """Register the parent ai-rules repository path in ~/.ai-rules/config.json.

    When install_skill=True, also installs the interactive Antigravity skill
    to skill_dest_dir/ai-rules-interactive/SKILL.md.
    """
    resolved = validate_source_root(source_root)

    existing = load_user_config(config_path)
    effective_remote = (
        remote_url.strip()
        if remote_url is not None
        else (existing.remote_url if existing is not None else "")
    )
    config = UserConfig(
        schema_version=1,
        default_source=str(resolved),
        remote_url=effective_remote,
    )
    save_user_config(config_path, config, dry_run=dry_run)

    actions = [
        f"SET_SOURCE {resolved}",
        f"WRITE_CONFIG {config_path}",
    ]
    if effective_remote:
        actions.append(f"SET_REMOTE_URL {effective_remote}")

    if install_skill:
        src_skill = resolved / "skills" / INTERACTIVE_SKILL_NAME / "SKILL.md"
        if not src_skill.is_file():
            raise ValueError(f"Bundled skill file not found: {src_skill}")
        dest_skill = skill_dest_dir.expanduser().resolve() / INTERACTIVE_SKILL_NAME / "SKILL.md"
        if not dry_run:
            write_utf8_atomic(dest_skill, read_utf8(src_skill))
        actions.append(f"INSTALL_SKILL {dest_skill}")

    return actions
