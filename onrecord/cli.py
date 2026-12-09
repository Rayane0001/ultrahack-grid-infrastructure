"""onrecord init | collect [source] | worker | serve | ask "question" | eval | journal note "<what>" | replay <date> |
mcp | teams"""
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
    e = sub.add_parser("eval", help="run the fixed question set and store the measures (M2)")
    e.add_argument("ids", nargs="*", help="only the questions whose id starts with one of these (q5, trap-person)")
    e.add_argument("--dev", action="store_true", help="fast loop: cached model answers, nothing on the scoreboard")
    e.add_argument("--bench", action="store_true", help="every written question, scorecard by kind, dev beside holdout")
    e.add_argument("--holdout", action="store_true", help="the hidden half of hand.yaml: its score, nothing else")
    e.add_argument("--bulk", action="store_true", help="thousands of cases generated from the record, no model")
    e.add_argument("--model", type=int, default=0, metavar="K", help="with --bulk: K cases per family via the model")
    e.add_argument("--all-langs", action="store_true", help="with --bulk: every case in all four languages")
    e.add_argument("--online", type=int, default=0, metavar="N", help="with --bulk: N facts against the live Elia API")
    e.add_argument("--audit", metavar="DB", help="audit every logged answer of a database copy (production)")
    e.add_argument("--recall", action="store_true", help="M8: November 2026 events found in the replayed digests")
    e.add_argument("--human", metavar="CSV", help="M6: a person's stance labels (data/manual/m6.csv) against the "
                   "model's")
    e.add_argument("--m6-sheet", action="store_true", help="M6: write the 50 rows a person labels, data/manual/m6.csv")
    e.add_argument("--experts", metavar="DB", help="M12: add the questions rated on /review in a database copy to the "
                   "stretch set")
    e.add_argument("--complete", action="store_true", help="M11: last 30 days of price events, outages of 300 MW or "
                   "more and decisions, found in the replayed digests")
    j = sub.add_parser("journal", help="O7: log what a person did to the running service")
    j.add_argument("action", choices=["note"])
    j.add_argument("text")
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

        from onrecord.facts import alerts

        alerts.proof()  # the spike script imports scikit-learn (2 s): at start, not in the first answer that needs it
        uvicorn.run("onrecord.surfaces.web:app", host=args.host, port=args.port)
    elif args.cmd == "journal":
        from onrecord import db, interventions

        interventions.note(db.connect(), args.text)
    elif args.cmd == "replay":
        from onrecord.replay import main as replay

        replay(args.date)
    elif args.cmd == "eval":
        from onrecord.evals import run

        if args.bench:
            from onrecord.evals import bench

            bench.main(args.ids)
        elif args.human or args.m6_sheet or args.experts:
            from pathlib import Path

            from onrecord import db
            from onrecord.evals import human

            if args.m6_sheet:
                print(f"M6: {human.ROWS} rows to label in {human.sheet()}")
            elif args.human:
                print(human.agreement(db.connect(), Path(args.human)))
            else:
                print(f"M12: {human.experts(args.experts)} expert questions added to the stretch set")
        elif args.complete:
            from onrecord.evals import complete

            complete.main()
        elif args.recall:
            from onrecord.evals import recall

            recall.main()
        elif args.audit:
            from onrecord.evals import bulk

            bulk.audit_log(args.audit)
        elif args.bulk:
            from onrecord.evals import bulk

            bulk.main(args.model, args.all_langs, args.online, args.ids)
        else:
            run.main(args.ids, args.dev, args.holdout)
    else:
        module = {"init": "onrecord.worker", "worker": "onrecord.worker",
                  "mcp": "onrecord.surfaces.mcp", "teams": "onrecord.surfaces.teams"}[args.cmd]
        getattr(__import__(module, fromlist=["_"]), "init" if args.cmd == "init" else "main")()
    return 0


if __name__ == "__main__":
    sys.exit(main())
