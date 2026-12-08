import argparse
from pathlib import Path

import ifcopenshell
from rdflib import Graph

from .converter import ifc_to_bot, tbox


def main():
    parser = argparse.ArgumentParser(description="Explore the Duplex IFC as linked data")
    commands = parser.add_subparsers(dest="command", required=True)
    convert = commands.add_parser("convert")
    convert.add_argument("ifc", type=Path)
    convert.add_argument("--out", type=Path, default=Path("build"))
    walls = commands.add_parser("walls")
    walls.add_argument("graph", type=Path)
    check = commands.add_parser("validate")
    check.add_argument("graph", type=Path)
    check.add_argument("--demo-broken", action="store_true", help="Remove one wall GlobalId in memory")
    simulate = commands.add_parser("simulate")
    simulate.add_argument("graph", type=Path)
    simulate.add_argument("--out", type=Path, default=Path("build/sitegraph.trig"))
    evidence = commands.add_parser("evidence")
    evidence.add_argument("dataset", type=Path)
    load = commands.add_parser("load")
    load.add_argument("dataset", type=Path)
    ask_cmd = commands.add_parser("ask")
    ask_cmd.add_argument("question")
    ask_cmd.add_argument("--offline", action="store_true")
    ask_cmd.add_argument("--dataset", type=Path, default=Path("build/sitegraph.trig"))
    args = parser.parse_args()
    if args.command in {"ask", "load"}:
        from . import qa
        try:
            if args.command == "load":
                return qa.load_dataset(args.dataset)
            return qa.ask(args.question, args.offline, args.dataset)
        except Exception as error:
            parser.exit(1, f"SiteGraph: {error}\n")
    if args.command == "simulate":
        from .observations import simulate
        return simulate(args.graph, args.out)
    if args.command == "evidence":
        from .observations import show_evidence
        return show_evidence(args.dataset)
    if args.command == "validate":
        from .validation import validate_file
        return validate_file(args.graph, args.demo_broken)
    if args.command == "convert":
        graph = ifc_to_bot(ifcopenshell.open(str(args.ifc))) + tbox
        args.out.mkdir(parents=True, exist_ok=True)
        for filename, fmt in [("planned.ttl", "turtle"), ("planned.jsonld", "json-ld")]:
            graph.serialize(args.out / filename, format=fmt)
        print(f"Exported {len(graph)} triples to {args.out}")
    else:
        graph = Graph().parse(args.graph)
        query = Path(__file__).with_name("walls.rq").read_text()
        print("Storey\tWall GlobalId")
        for storey, wall in graph.query(query):
            print(f"{storey}\t{wall}")



