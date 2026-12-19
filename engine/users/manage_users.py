"""Step 13 - Manage users, bot access and the audit log from the command line.

    python -m engine.users.manage_users add-user alice              # asks for a password (member)
    python -m engine.users.manage_users add-user admin --role admin
    python -m engine.users.manage_users grant alice study_assistant
    python -m engine.users.manage_users revoke alice study_assistant
    python -m engine.users.manage_users users
    python -m engine.users.manage_users passwd alice                # also signs alice out everywhere
    python -m engine.users.manage_users disable alice               # / enable alice
    python -m engine.users.manage_users audit --limit 30            # latest events
    python -m engine.users.manage_users audit --verify              # check the hash chain
    python -m engine.users.manage_users profile ali --grade 6 --language roman_urdu   # Step 15f
    python -m engine.users.manage_users add-student ali --grade 6 --language roman_urdu   # account, profile, tutor

Passwords are asked for without echo, never taken as arguments (arguments end
up in shell history and process lists). --password-stdin reads one line
instead, for scripts.
"""

import argparse
import asyncio
import getpass
import sys

from engine import ROOT
from engine.bot_config import load_bot
from engine.tutoring.profile import GRADES, LANGUAGES, Profile
from engine.users.auth import AuthStore

BOTS_DIR = ROOT / "bots"


def read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != first:
        sys.exit("Passwords do not match.")
    return first


def known_bots() -> set[str]:
    return {load_bot(p).id for p in BOTS_DIR.glob("*.yaml")}


TUTOR = "camillo_tutor"


async def add_student(store: AuthStore, username: str, password: str, grade: int, language: str,
                      bots: tuple[str, ...] = (TUTOR,), by: str = "cli") -> None:
    """A student account in one step (Camillo Phase 2, "Student accounts"): a member, their grade and
    preferred language (Step 15f's profile, read on every turn), and the tutor. Each part is audited.
    Self sign-up waits for Phase 3: the users are children, so it needs parental consent first."""
    profile = Profile(grade, language)  # checked before anything is written
    unknown = set(bots) - known_bots()
    if unknown:
        raise ValueError(f"No bot {sorted(unknown)}. Bots: {', '.join(sorted(known_bots()))}")
    await store.create_user(username, password, "member")
    await store.audit(by, "user.create", detail={"username": username, "role": "member"})
    await store.set_profile(username, profile, by=by)
    await store.audit(by, "profile.set", detail={"username": username, "grade": grade, "language": language})
    for bot in bots:
        await store.grant(username, bot)
        await store.audit(by, "access.grant", bot_id=bot, detail={"username": username})


async def run(args):
    store = await AuthStore().open()
    try:
        if args.command == "add-user":
            await store.create_user(args.username, read_password(args.password_stdin), args.role)
            await store.audit("cli", "user.create", detail={"username": args.username, "role": args.role})
            print(f"Created {args.role} '{args.username}'.")
        elif args.command == "add-student":
            await add_student(store, args.username, read_password(args.password_stdin), args.grade, args.language,
                              tuple(args.bot or [TUTOR]))
            print(f"Created student '{args.username}': grade {args.grade}, {args.language}, "
                  f"using {', '.join(args.bot or [TUTOR])}.")
        elif args.command == "passwd":
            await store.set_password(args.username, read_password(args.password_stdin))
            await store.audit("cli", "user.password", detail={"username": args.username})
            print(f"Password changed; '{args.username}' was signed out everywhere.")
        elif args.command in ("disable", "enable"):
            await store.set_disabled(args.username, args.command == "disable")
            await store.audit("cli", f"user.{args.command}", detail={"username": args.username})
            print(f"'{args.username}' {args.command}d.")
        elif args.command in ("grant", "revoke"):
            if args.command == "grant" and args.bot not in known_bots():
                sys.exit(f"No bot '{args.bot}'. Bots: {', '.join(sorted(known_bots()))}")
            await getattr(store, args.command)(args.username, args.bot)
            await store.audit("cli", f"access.{args.command}", bot_id=args.bot, detail={"username": args.username})
            print(f"{args.command.capitalize()}ed '{args.bot}' for '{args.username}'.")
        elif args.command == "profile":  # Step 15f: grade and preferred language, set here, never by the model
            if args.grade is not None or args.language is not None:
                old = await store.get_profile(args.username) or Profile()
                new = Profile(args.grade if args.grade is not None else old.grade, args.language or old.language)
                await store.set_profile(args.username, new, by="cli")
                await store.audit("cli", "profile.set", detail={"username": args.username, "grade": new.grade,
                                                                "language": new.language})
            print(f"{args.username}: {await store.get_profile(args.username) or 'no profile'}")
        elif args.command == "users":
            for u in await store.list_users():
                state = " (disabled)" if u["disabled"] else ""
                bots = "all bots" if u["role"] == "admin" else (", ".join(u["bots"]) or "no bots")
                print(f"{u['username']:20} {u['role']:7} {bots}{state}")
        elif args.command == "audit":
            if args.verify:
                ok, count, bad = await store.verify_audit()
                print(f"Audit log intact: {count} rows." if ok else
                      f"Audit log BROKEN at row {bad} (after {count} intact rows): a row was changed or removed.")
                sys.exit(0 if ok else 1)
            for e in reversed(await store.audit_entries(args.limit)):
                where = " ".join(x for x in (e["bot_id"], (e["thread_id"] or "")[:8]) if x)
                print(f"{e['ts']}  {e['actor']:14} {e['action']:20} {where:28} {e['detail'] or ''}")
    except ValueError as e:
        sys.exit(str(e))
    finally:
        await store.close()


def main():
    parser = argparse.ArgumentParser(description="Users, bot access and the audit log.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("add-user")
    p.add_argument("username")
    p.add_argument("--role", default="member", choices=["member", "admin"])
    p.add_argument("--password-stdin", action="store_true")
    p = sub.add_parser("add-student", help="a student: member account, grade, preferred language, the tutor")
    p.add_argument("username")
    p.add_argument("--grade", type=int, choices=GRADES, required=True)
    p.add_argument("--language", choices=sorted(LANGUAGES), required=True)
    p.add_argument("--bot", action="append", help=f"bot to grant (repeatable; default {TUTOR})")
    p.add_argument("--password-stdin", action="store_true")
    p = sub.add_parser("passwd")
    p.add_argument("username")
    p.add_argument("--password-stdin", action="store_true")
    for name in ("disable", "enable"):
        sub.add_parser(name).add_argument("username")
    for name in ("grant", "revoke"):
        p = sub.add_parser(name)
        p.add_argument("username")
        p.add_argument("bot")
    p = sub.add_parser("profile", help="show or set a student's grade and preferred language (Step 15f)")
    p.add_argument("username")
    p.add_argument("--grade", type=int, choices=GRADES)
    p.add_argument("--language", choices=sorted(LANGUAGES))
    sub.add_parser("users")
    p = sub.add_parser("audit")
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--verify", action="store_true")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
