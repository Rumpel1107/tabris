import argparse
import config
import logging

from core.account import deactivate_account, export_user, purge_account, purge_done_tasks, purge_due_accounts, purge_old_messages, reactivate_account
from core.db import get_user_records


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.admin",
        description="Operator tools. These act on the real database and are never reachable from a chat.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    export_command = commands.add_parser("export", help="Write everything stored about one user to a JSON file.")
    export_command.add_argument("user_id", type=int, help="Numeric id of the user")

    deactivate_command = commands.add_parser("deactivate", help="Export a user's data, then stop their account from conversing.")
    deactivate_command.add_argument("user_id", type=int, help="Numeric id of the user")

    reactivate_command = commands.add_parser("reactivate", help="Destroy a deactivated user's export and let their account converse again.")
    reactivate_command.add_argument("user_id", type=int, help="Numeric id of the user")

    commands.add_parser("purge-auto", help="Erase every deactivated account whose grace window has ended, every message past the retention window, and every scheduled task done past the same window. This is the scheduled pass: it asks nothing.")

    purge_force_command = commands.add_parser("purge-force", help="Erase one deactivated account by hand. Irreversible.")
    purge_force_command.add_argument("user_id", type=int, help="Numeric id of the user")
    purge_force_command.add_argument("--skip-grace", action="store_true", help="Erase now instead of waiting for the grace window to end")

    return parser


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    if args.command == "export":
        print(f"Written: {export_user(config.DB_PATH, args.user_id)}")
    elif args.command == "deactivate":
        records = get_user_records(config.DB_PATH, args.user_id)
        user = records["user"]
        print(f"About to deactivate user {args.user_id}: {user['name']}")
        print(f"  Location: {user['location'] or '(none)'}")
        print(f"  Channels: {', '.join(records['channels']) or '(none)'}")
        print(f"  Facts: {len(records['facts'])}")
        print(f"  Messages: {len(records['messages'])}")
        confirmation = input(f"Type the name exactly ({user['name']}) to confirm: ")
        if confirmation != user["name"]:
            print("Confirmation did not match. Nothing was changed.")
            return
        path = deactivate_account(config.DB_PATH, args.user_id)
        print(f"Deactivated. Export written to {path}")
    elif args.command == "reactivate":
        user = get_user_records(config.DB_PATH, args.user_id)["user"]
        print(f"About to reactivate user {args.user_id}: {user['name']}")
        print(f"  Location: {user['location'] or '(none)'}")
        confirmation = input(f"Type the name exactly ({user['name']}) to confirm: ")
        if confirmation != user["name"]:
            print("Confirmation did not match. Nothing was changed.")
            return
        removed = reactivate_account(config.DB_PATH, args.user_id)
        destroyed = ", ".join(removed) if removed else "no export file was left to destroy"
        print(f"Reactivated. Export: {destroyed}")
    elif args.command == "purge-auto":
        purged = purge_due_accounts(config.DB_PATH)
        erased = ", ".join(str(user_id) for user_id in purged) if purged else "none were due"
        print(f"Erased {len(purged)} account(s): {erased}")
        messages = purge_old_messages(config.DB_PATH)
        print(f"Erased {messages} message(s) older than {config.MESSAGE_RETENTION_DAYS} days")
        tasks = purge_done_tasks(config.DB_PATH)
        print(f"Erased {tasks} done task(s) older than {config.MESSAGE_RETENTION_DAYS} days")
    elif args.command == "purge-force":
        user = get_user_records(config.DB_PATH, args.user_id)["user"]
        print(f"About to erase user {args.user_id}: {user['name']}")
        print(f"  Location: {user['location'] or '(none)'}")
        print("  This erases every trace of them and cannot be undone.")
        confirmation = input(f"Type the name exactly ({user['name']}) to confirm: ")
        if confirmation != user["name"]:
            print("Confirmation did not match. Nothing was changed.")
            return
        try:
            purge_account(config.DB_PATH, args.user_id, ignore_deadline=args.skip_grace)
        except ValueError as refusal:
            print(f"Refused: {refusal}")
            return
        print(f"Erased user {args.user_id}. Nothing of theirs is left.")


if __name__ == "__main__":
    logging.basicConfig(
        level=config.LOG_LEVEL,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )
    main()
