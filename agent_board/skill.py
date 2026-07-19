from __future__ import annotations

from dataclasses import dataclass
from importlib import resources
from pathlib import Path
import hashlib

from .errors import BoardError

DEFAULT_SKILL_TARGET = Path('.agents') / 'skills' / 'agent-kanban' / 'SKILL.md'
SUPPORTED_AGENT_PROFILES = ('generic', 'codex', 'claude-code', 'cursor', 'aider', 'github-copilot')


@dataclass(frozen=True)
class SkillCheck:
    target: Path
    exists: bool
    matches_packaged: bool
    target_sha256: str | None
    packaged_sha256: str


def packaged_skill_text() -> str:
    try:
        return resources.files('agent_board').joinpath('SKILL.md').read_text(encoding='utf-8')
    except FileNotFoundError as exc:
        raise BoardError('Packaged SKILL.md is missing') from exc


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def install_skill(root: Path, target: str | Path | None = None, *, force: bool = False) -> Path:
    relative_target = Path(target) if target else DEFAULT_SKILL_TARGET
    destination = relative_target if relative_target.is_absolute() else root / relative_target
    text = packaged_skill_text()
    if destination.exists() and not force:
        existing = destination.read_text(encoding='utf-8')
        if existing != text:
            raise BoardError(f'Skill already exists and differs: {destination}. Re-run with --force to overwrite.')
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(text, encoding='utf-8')
    return destination


def check_skill(root: Path, target: str | Path | None = None) -> SkillCheck:
    relative_target = Path(target) if target else DEFAULT_SKILL_TARGET
    destination = relative_target if relative_target.is_absolute() else root / relative_target
    packaged = packaged_skill_text()
    packaged_hash = _sha256_text(packaged)
    if not destination.exists():
        return SkillCheck(destination, False, False, None, packaged_hash)
    current = destination.read_text(encoding='utf-8')
    current_hash = _sha256_text(current)
    return SkillCheck(destination, True, current_hash == packaged_hash, current_hash, packaged_hash)


def profile_guidance(profile: str) -> str:
    if profile not in SUPPORTED_AGENT_PROFILES:
        raise BoardError(f"Unsupported agent profile: {profile}. Supported profiles: {', '.join(SUPPORTED_AGENT_PROFILES)}")
    common = {
        'generic': 'Use these instructions as the system-level operating procedure for any coding agent.',
        'codex': 'For Codex-style agents, inspect the repository first, then use shell commands to run boardctl before editing code.',
        'claude-code': 'For Claude Code, treat boardctl commands as mandatory project-management actions and keep task notes concise.',
        'cursor': 'For Cursor, keep edits scoped to affected_areas and use terminal commands for boardctl state transitions.',
        'aider': 'For aider, load the task context before selecting files, and avoid adding files outside affected_areas unless the task is updated.',
        'github-copilot': 'For GitHub Copilot coding agent workflows, map each task to a branch/PR and submit rather than marking work done.',
    }
    return common[profile]


def agent_instructions(
    agent: str = 'agent-01',
    *,
    skill_path: str | Path = DEFAULT_SKILL_TARGET,
    capabilities: list[str] | None = None,
    profile: str = 'generic',
    include_git: bool = False,
) -> str:
    if profile not in SUPPORTED_AGENT_PROFILES:
        raise BoardError(f"Unsupported agent profile: {profile}. Supported profiles: {', '.join(SUPPORTED_AGENT_PROFILES)}")
    caps = ', '.join(capabilities or []) or 'none declared'
    cap_flags = ''.join(f' --capability {cap}' for cap in (capabilities or []))
    git_steps = ''
    if include_git:
        git_steps = '''
Optional Git workflow after claiming a task:
boardctl git-start <TASK-ID> --agent {agent}
# Work inside the reported worktree.
boardctl git-guard <TASK-ID>
boardctl git-commit <TASK-ID> --agent {agent}
'''.format(agent=agent)
    return f'''You are {agent} working in this repository under the Agent Kanban protocol.

Agent profile: {profile}
{profile_guidance(profile)}

Before changing code, read and follow the skill at:
{skill_path}

Operational rules:
1. Use boardctl for all task-board operations; do not edit task cards directly.
2. Claim exactly one eligible task before doing implementation work.
3. Use your declared capabilities when selecting work: {caps}.
4. Read the task context with boardctl context <TASK-ID>.
5. Stay within the task's affected_areas unless the card is updated through boardctl.
6. If the task is too large, split it. If it is ambiguous or unsafe, block it with a clear reason.
7. Run the task verification commands before submitting.
8. Submit for review; do not mark your own work as done.

Suggested first commands:
boardctl doctor
boardctl claim-next --agent {agent}{cap_flags}
boardctl context <TASK-ID>
{git_steps}'''
