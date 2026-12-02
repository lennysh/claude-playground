#!/usr/bin/env python3
"""
claude-sessions — list, resume, archive, restore, and delete Claude Code sessions.

Symlink it as `claude-resume` to get a shortcut that defaults to `resume`.

Run with no arguments for an interactive menu, or use subcommands:

    claude-sessions.py                    # interactive
    claude-sessions.py list [--archived] [--project TEXT] [--search TEXT]
    claude-sessions.py resume [ID|TEXT] [--fork] [-- CLAUDE_ARGS...]
    claude-sessions.py archive ID [ID...]
    claude-sessions.py restore ID [ID...]
    claude-sessions.py delete  ID [ID...] [--archived] [-y]

IDs can be any unique prefix of the session UUID (e.g. "a1b2").

A session is made of:
    ~/.claude/projects/<project>/<id>.jsonl   transcript
    ~/.claude/projects/<project>/<id>/        subagent transcripts, tool results
    ~/.claude/file-history/<id>/              file edit backups (for rewind)
    ~/.claude/session-env/<id>/               session environment

Archiving moves all of those into the archive dir (default ~/.claude-archive,
override with --archive-dir or $CLAUDE_SESSIONS_ARCHIVE), mirroring the same
layout, so archived sessions disappear from /resume and can be restored later.

Sessions that are currently running are flagged LIVE and are protected
unless --force is given.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
DEFAULT_ARCHIVE = Path(os.environ.get("CLAUDE_SESSIONS_ARCHIVE", Path.home() / ".claude-archive"))
# Per-session sibling dirs (relative to the root) that travel with a session.
SIDE_DIRS = ("file-history", "session-env")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

# ----------------------------------------------------------------- colours

USE_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


def dim(t): return c(t, "2")
def bold(t): return c(t, "1")
def red(t): return c(t, "31")
def green(t): return c(t, "32")
def yellow(t): return c(t, "33")
def cyan(t): return c(t, "36")


# ----------------------------------------------------------------- model

@dataclass
class Session:
    id: str
    root: Path            # ~/.claude or archive root
    project_dir: str      # dir name under <root>/projects
    transcript: Path
    mtime: float
    title: str = ""
    first_prompt: str = ""
    cwd: str = ""
    prompts: int = 0
    cost: float | None = None
    live: bool = False
    archived: bool = False
    extra_paths: list[Path] = field(default_factory=list)

    @property
    def paths(self) -> list[Path]:
        return [self.transcript, *self.extra_paths]

    @property
    def size(self) -> int:
        return sum(path_size(p) for p in self.paths)

    @property
    def project(self) -> str:
        if self.cwd:
            return Path(self.cwd).name or self.cwd
        return self.project_dir

    @property
    def label(self) -> str:
        return self.title or self.first_prompt or dim("(no prompts)")


def path_size(p: Path) -> int:
    try:
        if p.is_symlink() or p.is_file():
            return p.lstat().st_size
        return sum(f.lstat().st_size for f in p.rglob("*") if f.is_file() or f.is_symlink())
    except OSError:
        return 0


def human(n: float) -> str:
    for unit in ("B", "K", "M", "G"):
        if n < 1024 or unit == "G":
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return str(n)


def one_line(text: str, limit: int = 200) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


# ----------------------------------------------------------------- discovery

def live_session_ids() -> set[str]:
    live = set()
    for f in (CLAUDE_DIR / "sessions").glob("*.json"):
        try:
            d = json.loads(f.read_text())
            pid, sid = int(d["pid"]), d["sessionId"]
            os.kill(pid, 0)
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            continue
        live.add(sid)
    return live


def parse_transcript(s: Session) -> None:
    """Extract title / cwd / prompt count cheaply (only JSON-decode lines we need)."""
    custom = ai = agent = None
    try:
        with s.transcript.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                head = line[:120]
                if '"type":"custom-title"' in head:
                    custom = _get(line, "customTitle") or custom
                elif '"type":"ai-title"' in head:
                    ai = _get(line, "aiTitle") or ai
                elif '"type":"agent-name"' in head:
                    agent = _get(line, "agentName") or agent
                elif '"type":"cost-state"' in head:
                    v = _get(line, "totalCostUSD")
                    if isinstance(v, (int, float)):
                        s.cost = v
                elif '"type":"user"' in line and '"isSidechain":false' in line:
                    # Real human prompts have string content; tool results are lists.
                    if '"content":"' not in line and '"origin":{"kind":"human"}' not in line:
                        continue
                    try:
                        d = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    content = d.get("message", {}).get("content")
                    if isinstance(content, list):
                        texts = [b.get("text", "") for b in content
                                 if isinstance(b, dict) and b.get("type") == "text"]
                        content = " ".join(texts) if texts else None
                    if not isinstance(content, str) or d.get("isMeta"):
                        continue
                    if content.lstrip().startswith(("<command-", "<local-command", "<task-notification", "<system-reminder")):
                        continue
                    s.prompts += 1
                    if not s.first_prompt:
                        s.first_prompt = one_line(content)
                    if not s.cwd:
                        s.cwd = d.get("cwd", "")
                if not s.cwd and '"cwd":"' in line:
                    m = re.search(r'"cwd":"((?:[^"\\]|\\.)*)"', line)
                    if m:
                        s.cwd = json.loads(f'"{m.group(1)}"')
    except OSError:
        pass
    s.title = one_line(custom or agent or ai or "")


def _get(line: str, key: str):
    try:
        return json.loads(line).get(key)
    except json.JSONDecodeError:
        return None


def discover(root: Path, archived: bool, live: set[str]) -> list[Session]:
    sessions = []
    projects = root / "projects"
    if not projects.is_dir():
        return sessions
    for pdir in projects.iterdir():
        if not pdir.is_dir():
            continue
        for t in pdir.glob("*.jsonl"):
            sid = t.stem
            if not UUID_RE.match(sid):
                continue
            s = Session(id=sid, root=root, project_dir=pdir.name, transcript=t,
                        mtime=t.stat().st_mtime, archived=archived, live=sid in live)
            extras = [pdir / sid] + [root / d / sid for d in SIDE_DIRS]
            s.extra_paths = [p for p in extras if p.exists()]
            parse_transcript(s)
            sessions.append(s)
    return sessions


# ----------------------------------------------------------------- actions

def move_session(s: Session, dest_root: Path, dry: bool) -> None:
    for src in s.paths:
        rel = src.relative_to(s.root)
        dst = dest_root / rel
        if dst.exists():
            raise FileExistsError(f"destination already exists: {dst}")
        if dry:
            print(dim(f"  would move {src} -> {dst}"))
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))


def delete_session(s: Session, dry: bool) -> None:
    for p in s.paths:
        if dry:
            print(dim(f"  would delete {p}"))
        elif p.is_dir() and not p.is_symlink():
            shutil.rmtree(p)
        else:
            p.unlink(missing_ok=True)


def do_action(action: str, targets: list[Session], archive_root: Path,
              force: bool, dry: bool) -> int:
    done = 0
    for s in targets:
        name = f"{s.id[:8]} {one_line(s.title or s.first_prompt, 50) or '(no prompts)'!r}"
        if s.live and not force:
            print(yellow(f"  skip {name}: session is LIVE (use --force to override)"))
            continue
        try:
            if action == "archive":
                if s.archived:
                    print(yellow(f"  skip {name}: already archived"))
                    continue
                move_session(s, archive_root, dry)
            elif action == "restore":
                if not s.archived:
                    print(yellow(f"  skip {name}: not archived"))
                    continue
                move_session(s, CLAUDE_DIR, dry)
            elif action == "delete":
                delete_session(s, dry)
        except OSError as e:
            print(red(f"  error {name}: {e}"))
            continue
        verb = {"archive": "archived", "restore": "restored", "delete": "deleted"}[action]
        print(green(f"  {'(dry run) ' if dry else ''}{verb} {name}"))
        done += 1
    return done


def encode_project(path: str) -> str:
    """How Claude Code names a project dir: every non-alphanumeric char -> '-'."""
    return re.sub(r"[^a-zA-Z0-9]", "-", path)


def resume_session(s: Session, archive_root: Path, extra: list[str], fork: bool,
                   dry: bool) -> int:
    """chdir into the session's project and exec `claude --resume <id>`.
    Only returns (with a non-zero code) if it could not launch."""
    if s.archived:
        if not confirm(f"  {s.id[:8]} is archived. Restore it and resume? [y/N]: "):
            return 1
        if not do_action("restore", [s], archive_root, force=False, dry=dry):
            return 1
    if s.live and not fork:
        print(yellow(f"  {s.id[:8]} is LIVE in another terminal. Resuming it twice means two "
                     "processes writing one transcript."))
        if not confirm("  resume anyway? (or quit and use --fork) [y/N]: "):
            return 1
    if not s.cwd:
        print(red(f"  {s.id[:8]} has no recorded project directory (empty session); nothing to resume"))
        return 1
    if not os.path.isdir(s.cwd):
        print(red(f"  project directory no longer exists: {s.cwd}"))
        return 1
    if encode_project(s.cwd) != s.project_dir:
        print(yellow(f"  warning: {s.cwd} doesn't match the session's project dir "
                     f"{s.project_dir}; claude may not find the session"))
    claude = shutil.which("claude")
    if not claude:
        print(red("  'claude' not found on PATH"))
        return 1
    argv = ["claude", "--resume", s.id] + (["--fork-session"] if fork else []) + extra
    shown = f"cd {sh_quote(s.cwd)} && {' '.join(sh_quote(a) for a in argv)}"
    if dry:
        print(f"  (dry run) {shown}")
        return 0
    label = one_line(s.title or s.first_prompt, 60)
    print(green(f"  resuming {s.id[:8]} {label!r}"))
    print(dim(f"  {shown}"))
    sys.stdout.flush()
    os.chdir(s.cwd)
    os.execv(claude, argv)
    return 1  # not reached


def sh_quote(a: str) -> str:
    import shlex
    return shlex.quote(a)


def pick_and_resume(sessions: list[Session], query: str | None, args, extra: list[str]) -> int:
    """Resolve QUERY (ID prefix or search text) to one session, prompting if needed."""
    pool = [x for x in sessions if x.prompts > 0]
    if query:
        by_id = [x for x in sessions if x.id.startswith(query.lower())]
        matches = by_id if len(by_id) == 1 else apply_filters(pool, None, query, args.sort)
    else:
        matches = pool
    matches = apply_filters(matches, args.project, args.search, args.sort)
    if not matches:
        print(red(f"  no sessions match {query!r}" if query else "  no sessions"))
        return 1
    if len(matches) == 1:
        target = matches[0]
    else:
        print_table(matches)
        try:
            ans = input(bold("\nresume which #? (enter to cancel) ")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 1
        if not ans:
            return 1
        try:
            (i,) = parse_selection(ans, len(matches))
        except ValueError:
            print(red("  pick a single number"))
            return 1
        target = matches[i]
    return resume_session(target, args.archive_dir, extra, args.fork, args.dry_run)


# ----------------------------------------------------------------- display

def print_table(sessions: list[Session], numbered: bool = True) -> None:
    width = shutil.get_terminal_size((120, 20)).columns
    proj_w = min(24, max([len(s.project) for s in sessions] + [7]))
    first = "#" if numbered else "ID"
    num_w = 3 if numbered else 8
    hdr = f"{first:>{num_w}}  {'LAST ACTIVE':16}  {'SIZE':>6}  {'#P':>3}  {'PROJECT':{proj_w}}  TITLE"
    print(bold(hdr))
    fixed = num_w + 2 + 16 + 2 + 6 + 2 + 3 + 2 + proj_w + 2
    title_w = max(20, width - fixed - 1)
    for i, s in enumerate(sessions, 1):
        when = datetime.fromtimestamp(s.mtime).strftime("%Y-%m-%d %H:%M")
        tag = ""
        if s.live:
            tag = " [LIVE]"
        label = s.title or s.first_prompt or "(no prompts)"
        label = label[: title_w - len(tag)]
        if len(label) == title_w - len(tag):
            label = label[:-1] + "…"
        row_label = (dim(label) if not (s.title or s.first_prompt) else label) + (green(tag) if tag else "")
        num = f"{i:>3}" if numbered else s.id[:8]
        print(f"{cyan(num)}  {when}  {human(s.size):>6}  {s.prompts:>3}  "
              f"{s.project[:proj_w]:{proj_w}}  {row_label}")


def print_info(s: Session) -> None:
    print(bold(f"\nSession {s.id}") + (green("  [LIVE]") if s.live else "")
          + (yellow("  [ARCHIVED]") if s.archived else ""))
    print(f"  title        : {s.title or dim('-')}")
    print(f"  first prompt : {s.first_prompt or dim('-')}")
    print(f"  project      : {s.cwd or s.project_dir}")
    print(f"  last active  : {datetime.fromtimestamp(s.mtime):%Y-%m-%d %H:%M:%S}")
    print(f"  prompts      : {s.prompts}")
    if s.cost is not None:
        print(f"  cost (est.)  : ${s.cost:.2f}")
    print(f"  total size   : {human(s.size)}")
    for p in s.paths:
        print(dim(f"    {human(path_size(p)):>7}  {p}"))
    if not s.archived and s.cwd:
        print(f"  resume with  : cd {s.cwd!r} && claude --resume {s.id}")


# ----------------------------------------------------------------- selection

def parse_selection(text: str, count: int) -> list[int]:
    """'1,3,5-8' or 'all' -> sorted zero-based indices. Raises ValueError."""
    text = text.strip().lower()
    if text in ("all", "*"):
        return list(range(count))
    out: set[int] = set()
    for part in re.split(r"[,\s]+", text):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            lo, hi = int(a), int(b)
            if lo > hi:
                lo, hi = hi, lo
            out.update(range(lo, hi + 1))
        else:
            out.add(int(part))
    bad = [n for n in out if n < 1 or n > count]
    if bad:
        raise ValueError(f"out of range: {', '.join(map(str, sorted(bad)))}")
    if not out:
        raise ValueError("nothing selected")
    return sorted(n - 1 for n in out)


def resolve_ids(ids: list[str], pool: list[Session]) -> list[Session]:
    found = []
    for raw in ids:
        matches = [s for s in pool if s.id.startswith(raw.lower())]
        if not matches:
            sys.exit(red(f"no session matches {raw!r}"))
        if len(matches) > 1:
            sys.exit(red(f"{raw!r} is ambiguous: " + ", ".join(m.id[:12] for m in matches)))
        found.append(matches[0])
    return found


def apply_filters(sessions: list[Session], project: str | None, search: str | None,
                  sort: str) -> list[Session]:
    out = sessions
    if project:
        p = project.lower()
        out = [s for s in out if p in s.cwd.lower() or p in s.project_dir.lower()]
    if search:
        q = search.lower()
        out = [s for s in out if q in s.title.lower() or q in s.first_prompt.lower()
               or q in s.id or q in s.cwd.lower()]
    key = {"date": lambda s: s.mtime, "size": lambda s: s.size,
           "prompts": lambda s: s.prompts}[sort]
    return sorted(out, key=key, reverse=True)


def confirm(prompt: str, strong: bool = False) -> bool:
    try:
        ans = input(prompt).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return ans == "yes" if strong else ans in ("y", "yes")


# ----------------------------------------------------------------- interactive

HELP = f"""
{bold('Commands')}  (<sel> = numbers like 3  or  1,4,7-9  or  all)
  {cyan('a <sel>')}   archive (hide from /resume, restorable)
  {cyan('d <sel>')}   delete permanently
  {cyan('r <sel>')}   restore from archive          (archived view)
  {cyan('o <n>')}     open: cd into its project and resume it in claude
  {cyan('i <sel>')}   show details / file paths
  {cyan('/ text')}    search titles, prompts, paths  ({cyan('/')} alone clears)
  {cyan('p text')}    filter by project path         ({cyan('p')} alone clears)
  {cyan('s')}         cycle sort: date -> size -> prompts
  {cyan('v')}         toggle view: active <-> archived
  {cyan('e')}         hide/show empty sessions (0 prompts)
  {cyan('n')}         toggle dry-run mode
  {cyan('h')}         help        {cyan('q')}  quit
"""


def interactive(args) -> None:
    archive_root: Path = args.archive_dir
    view = "archived" if args.archived else "active"
    search, project, sort = args.search, args.project, args.sort
    hide_empty = False
    dry = args.dry_run
    reload = True
    all_sessions: list[Session] = []
    print(HELP)

    while True:
        if reload:
            live = live_session_ids()
            root = archive_root if view == "archived" else CLAUDE_DIR
            all_sessions = discover(root, view == "archived", live)
            reload = False
        shown = apply_filters(all_sessions, project, search, sort)
        if hide_empty:
            shown = [s for s in shown if s.prompts > 0]

        total = sum(s.size for s in shown)
        status = [f"view: {bold(view)}", f"sort: {sort}", f"{len(shown)} sessions, {human(total)}"]
        if search:
            status.append(f"search: {search!r}")
        if project:
            status.append(f"project: {project!r}")
        if hide_empty:
            status.append("hiding empty")
        if dry:
            status.append(yellow("DRY RUN"))
        print()
        if shown:
            print_table(shown)
        else:
            print(dim("  (no sessions)"))
        print(dim("  " + " | ".join(status)))

        try:
            line = input(bold("\n> ")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not line:
            continue
        cmd, _, rest = line.partition(" ")
        cmd, rest = cmd.lower(), rest.strip()

        if cmd in ("q", "quit", "exit"):
            return
        if cmd in ("h", "help", "?"):
            print(HELP)
            continue
        if cmd.startswith("/"):
            search = (cmd[1:] + (" " + rest if rest else "")).strip() or None
            continue
        if cmd == "p":
            project = rest or None
            continue
        if cmd == "s":
            sort = {"date": "size", "size": "prompts", "prompts": "date"}[sort]
            continue
        if cmd == "v":
            view = "active" if view == "archived" else "archived"
            reload = True
            continue
        if cmd == "e":
            hide_empty = not hide_empty
            continue
        if cmd == "n":
            dry = not dry
            continue
        if cmd == "o":
            try:
                (i,) = parse_selection(rest, len(shown))
            except ValueError:
                print(red("  give one row number, e.g. 'o 3'"))
                continue
            # On success this exec()s claude and never returns; we only get here
            # on dry run, cancel, or failure (an archived session may have been restored).
            resume_session(shown[i], archive_root, [], fork=False, dry=dry)
            reload = True
            continue
        if cmd in ("a", "d", "r", "i"):
            if not rest:
                print(red("  give a selection, e.g. 'd 3' or 'a 1,4-6'"))
                continue
            try:
                idx = parse_selection(rest, len(shown))
            except ValueError as e:
                print(red(f"  bad selection: {e}"))
                continue
            targets = [shown[i] for i in idx]
            if cmd == "i":
                for s in targets:
                    print_info(s)
                input(dim("\n  [enter to continue]"))
                continue
            action = {"a": "archive", "d": "delete", "r": "restore"}[cmd]
            if action == "restore" and view != "archived":
                print(red("  switch to the archived view first ('v')"))
                continue
            if action == "archive" and view == "archived":
                print(red("  these are already archived"))
                continue
            print()
            for s in targets:
                print(f"  {s.id[:8]}  {human(s.size):>6}  {s.project[:20]:20}  {one_line(s.title or s.first_prompt, 60)}")
            size = human(sum(s.size for s in targets))
            if action == "delete":
                ok = dry or confirm(red(f"\n  PERMANENTLY delete {len(targets)} session(s) ({size})? type 'yes': "), strong=True)
            else:
                ok = confirm(f"\n  {action} {len(targets)} session(s) ({size})? [y/N]: ")
            if not ok:
                print(dim("  cancelled"))
                continue
            do_action(action, targets, archive_root, args.force, dry)
            reload = True
            continue
        print(red(f"  unknown command {cmd!r} — 'h' for help"))


# ----------------------------------------------------------------- cli

def add_common(p: argparse.ArgumentParser, suppress: bool) -> None:
    """Shared options; on subparsers defaults are suppressed so they don't clobber
    values given before the subcommand."""
    def d(v):
        return argparse.SUPPRESS if suppress else v
    p.add_argument("--archive-dir", type=Path, default=d(DEFAULT_ARCHIVE),
                   help=f"archive location (default: {DEFAULT_ARCHIVE})")
    p.add_argument("--archived", action="store_true", default=d(False),
                   help="operate on archived sessions")
    p.add_argument("--project", default=d(None), help="only sessions whose project path contains TEXT")
    p.add_argument("--search", default=d(None), help="only sessions whose title/prompt/path contains TEXT")
    p.add_argument("--sort", choices=("date", "size", "prompts"), default=d("date"))
    p.add_argument("--force", action="store_true", default=d(False), help="allow acting on LIVE sessions")
    p.add_argument("-n", "--dry-run", action="store_true", default=d(False), help="show what would happen")


def main() -> None:
    ap = argparse.ArgumentParser(
        description="List, resume, archive, restore, and delete Claude Code sessions.",
        epilog="Run with no command for interactive mode.")
    add_common(ap, suppress=False)
    sub = ap.add_subparsers(dest="cmd")
    add_common(sub.add_parser("list", help="print sessions and exit"), suppress=True)
    for name in ("archive", "restore", "delete", "info"):
        sp = sub.add_parser(name, help=f"{name} sessions by ID prefix")
        add_common(sp, suppress=True)
        sp.add_argument("ids", nargs="+")
        if name == "delete":
            sp.add_argument("-y", "--yes", action="store_true", help="skip confirmation")
    rp = sub.add_parser("resume", help="cd into a session's project and run claude --resume",
                        description="Resume a session from anywhere. QUERY is an ID prefix or "
                                    "search text; with several matches (or none given) you pick "
                                    "from a list. Arguments after -- go to claude.")
    add_common(rp, suppress=True)
    rp.add_argument("query", nargs="?")
    rp.add_argument("--fork", action="store_true", help="resume into a new session ID (--fork-session)")

    argv = sys.argv[1:]
    # Invoked through a symlink named claude-resume -> behave like `resume`.
    if Path(sys.argv[0]).name.startswith("claude-resume"):
        argv = ["resume", *argv]
    extra: list[str] = []
    if "--" in argv:
        cut = argv.index("--")
        argv, extra = argv[:cut], argv[cut + 1:]
    args = ap.parse_args(argv)
    if extra and args.cmd != "resume":
        ap.error("arguments after -- are only used by 'resume'")
    args.archive_dir = args.archive_dir.expanduser()

    if args.cmd is None:
        if not sys.stdin.isatty():
            ap.error("interactive mode needs a terminal; use a subcommand")
        interactive(args)
        return

    live = live_session_ids()
    archived = args.archived or args.cmd == "restore"
    root = args.archive_dir if archived else CLAUDE_DIR
    sessions = discover(root, archived, live)

    if args.cmd == "resume":
        sys.exit(pick_and_resume(sessions, args.query, args, extra))

    if args.cmd == "list":
        shown = apply_filters(sessions, args.project, args.search, args.sort)
        if shown:
            print_table(shown, numbered=False)
        print(dim(f"{len(shown)} sessions, {human(sum(s.size for s in shown))}"))
        return

    targets = resolve_ids(args.ids, sessions)
    if args.cmd == "info":
        for s in targets:
            print_info(s)
        return
    if args.cmd == "delete" and not (args.yes or args.dry_run):
        for s in targets:
            print(f"  {s.id[:8]}  {human(s.size):>6}  {one_line(s.title or s.first_prompt, 60)}")
        if not confirm(red(f"PERMANENTLY delete {len(targets)} session(s)? type 'yes': "), strong=True):
            sys.exit("cancelled")
    n = do_action(args.cmd, targets, args.archive_dir, args.force, args.dry_run)
    sys.exit(0 if n == len(targets) else 1)


if __name__ == "__main__":
    main()
