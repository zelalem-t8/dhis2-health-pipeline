from __future__ import annotations

import argparse
import logging
import sys

import psycopg

from assistant.embeddings import FastEmbedder
from assistant.settings import conninfo


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="assistant", description="Ask your health data")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("index", help="build or refresh the indicator search index")
    search_p = sub.add_parser("search", help="find the indicators that match a question")
    search_p.add_argument("question")
    search_p.add_argument("-k", type=int, default=5)
    ask_p = sub.add_parser("ask", help="answer a question with an LLM over the warehouse")
    ask_p.add_argument("question")
    ask_p.add_argument("--provider", choices=["gemini", "groq"], help="override LLM_PROVIDER")
    ask_p.add_argument("--trace", action="store_true", help="print every tool result in full")
    answers_p = sub.add_parser("eval-answers", help="ask the 15 test questions and grade the answers")
    answers_p.add_argument("--provider", choices=["gemini", "groq"], help="override LLM_PROVIDER")
    answers_p.add_argument("--pause", type=float, default=0.0, help="seconds between questions (rate limits)")
    answers_p.add_argument("--only", nargs="+", metavar="ID", help="run only these case ids")
    eval_p = sub.add_parser("eval-search", help="score search against the test set")
    eval_p.add_argument("-v", "--verbose", action="store_true", help="show every case, not only misses")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    embedder = FastEmbedder()

    if args.command == "index":
        from assistant.index import build_index

        with psycopg.connect(conninfo("etl")) as conn:
            r = build_index(conn, embedder)
        print(f"{r.total} indicators indexed ({r.embedded} embedded, {r.removed} removed)")
        return 0

    from assistant.search import IndicatorSearch

    with psycopg.connect(conninfo("reader"), autocommit=True) as conn:
        search = IndicatorSearch(conn, embedder)
        if args.command == "ask":
            import json

            from assistant.agent import ask
            from assistant.llm import load_config, make_client
            from assistant.tools import Tools

            config = load_config(args.provider)
            answer = ask(make_client(config), config, Tools(conn, search), args.question)
            print(answer.text)
            print(f"\n[{answer.model}] {len(answer.steps)} tool call(s):")
            for step in answer.steps:
                result = step["result"]
                print(f"  - {step['tool']}({step['arguments']})")
                print(f"      -> {result.get('error') or result.get('source')}")
                if args.trace:
                    print("        " + json.dumps(result, default=str)[:2000])
            return 0 if answer.complete else 1
        if args.command == "eval-answers":
            from assistant.evaluate import evaluate_answers
            from assistant.llm import load_config, make_client
            from assistant.tools import Tools

            config = load_config(args.provider)
            run = evaluate_answers(make_client(config), config, Tools(conn, search), args.pause, args.only)
            for r in run["results"]:
                mark = "PASS" if r["passed"] else "FAIL"
                print(f"{mark} {r['id']:<26} {r['seconds']:>5}s  {r['reason']}")
                if not r["passed"]:
                    print(f"     answer: {r['answer'][:300]!r}")
            print(f"\n{run['model']}: {run['passed']} of {run['cases']} correct "
                  f"(saved to assistant/eval/results/answers-{config.provider}.json)")
            return 0
        if args.command == "search":
            for m in search.find(args.question, k=args.k):
                ranks = f"meaning #{m.vector_rank or '-'}, words #{m.text_rank or '-'}"
                print(f"{m.score:.4f}  {m.indicator_name:<60} ({ranks})")
            return 0

        from assistant.evaluate import evaluate, load_cases, summary

        results = evaluate(search, load_cases())
        for r in results:
            if args.verbose or r.rank != 1:
                mark = "ok  " if r.rank == 1 else (f"#{r.rank}  " if r.rank else "MISS")
                print(f"{mark} {r.question}\n      got: {r.got[:3]}")
        s = summary(results)
        print(f"\n{s['cases']} questions: hit@1 {s['hit@1']:.0%}, hit@3 {s['hit@3']:.0%}, hit@5 {s['hit@5']:.0%}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
