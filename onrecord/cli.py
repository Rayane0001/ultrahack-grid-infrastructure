"""onrecord init | collect [source] | worker | serve | ask "question" | eval | replay <date> | mcp | teams"""
import argparse
import json
import sys


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="onrecord")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="create the database, backfill every source, precompute facts")
    c = sub.add_parser("collect", help="collect one source, or every source that is due")
    c.add_argument("source", nargs="?")
    sub.add_parser("worker", help="run the 5-minute and nightly jobs")
    s = sub.add_parser("serve", help="web page, Teams endpoint, health")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    a = sub.add_parser("ask", help="ask a question (S1)")
    a.add_argument("question")
    a.add_argument("--profile")
    a.add_argument("--lang", choices=["en", "fr", "nl", "de"])
    a.add_argument("--as-of", help="ISO UTC instant: answer only from what was public then (R11)")
    a.add_argument("--user", default="cli:local", help="channel identifier, for follow-ups and the brief")
    a.add_argument("--json", action="store_true", help="print the answer object")
    sub.add_parser("eval", help="run the fixed question set and store the measures (M2)")
    r = sub.add_parser("replay", help="replay a day with only what was public at each instant (E1)")
    r.add_argument("date")
    sub.add_parser("mcp", help="MCP server on stdio (S6)")
    sub.add_parser("teams", help="Teams bot on port 3978, behind /api/messages (S2)")
    args = p.parse_args(argv)

    if args.cmd == "ask":
        from onrecord.ask import ask
        from onrecord.render.text import plain

        ans = ask(args.question, user=args.user, channel="cli", profile=args.profile, language=args.lang,
                  as_of=args.as_of)
        print(json.dumps(ans.to_dict(), ensure_ascii=False, indent=1) if args.json else plain(ans))
    elif args.cmd == "collect":
        from onrecord import collect, db

        conn = db.connect()
        for name in [args.source] if args.source else collect.due(conn):
            print(name, collect.run(conn, name))
    elif args.cmd == "serve":
        import uvicorn

        uvicorn.run("onrecord.surfaces.web:app", host=args.host, port=args.port)
    elif args.cmd == "replay":
        from onrecord.replay import main as replay

        replay(args.date)
    else:
        module = {"init": "onrecord.worker", "worker": "onrecord.worker", "eval": "onrecord.evals.run",
                  "mcp": "onrecord.surfaces.mcp", "teams": "onrecord.surfaces.teams"}[args.cmd]
        getattr(__import__(module, fromlist=["_"]), "init" if args.cmd == "init" else "main")()
    return 0


if __name__ == "__main__":
    sys.exit(main())
