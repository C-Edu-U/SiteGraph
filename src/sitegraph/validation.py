from pathlib import Path

from pyshacl import validate
from rdflib import Graph, Namespace
from rdflib.namespace import RDF

SG = Namespace("https://example.org/sitegraph#")


def validate_file(path, demo=False):
    graph = Graph().parse(path, format="json-ld" if path.suffix.lower() == ".jsonld" else None)
    if demo:
        walls = sorted(graph.subjects(RDF.type, SG.Wall))
        if not walls:
            raise ValueError("The broken-data demo requires a planned wall.")
        graph.remove((walls[0], SG.globalId, None))
        print(f"Demo removed the GlobalId from {walls[0]} in memory.")
    shapes = Graph().parse(Path(__file__).with_name("shapes.ttl"))
    conforms, _, report = validate(graph, shacl_graph=shapes)
    print(report)
    return 0 if conforms else 1
