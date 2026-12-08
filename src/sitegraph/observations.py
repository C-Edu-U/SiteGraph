from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from random import Random
from typing import NamedTuple

from rdflib import Dataset, Graph, Literal, URIRef
from rdflib.namespace import RDF, RDFS, XSD
from pyshacl import validate

from .converter import BOT, INST, PROV, SG, SOSA, TIME, tbox


class Detection(NamedTuple):
    obs_id: str
    camera: str
    element: URIRef
    detected: str
    confidence: Decimal
    timestamp: datetime


CAMERAS = {"Level 1": "camera_1", "Level 2": "camera_2"}
THRESHOLD = Decimal("0.80")
TARGETS = """
PREFIX sg: <https://example.org/sitegraph#>
PREFIX bot: <https://w3id.org/bot#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT DISTINCT ?element ?floor ?kind WHERE {
  ?storey a bot:Storey ; rdfs:label ?floor ; bot:hasSpace*/bot:containsElement ?element .
  VALUES ?floor { "Level 1" "Level 2" }
  VALUES ?kind { sg:Wall sg:Door sg:Window }
  ?element a ?kind .
} ORDER BY ?element ?floor ?kind
"""


G_PLANNED  = URIRef("https://example.org/graph/planned")
G_OBSERVED = URIRef("https://example.org/graph/observed")
G_DERIVED  = URIRef("https://example.org/graph/derived")
G_ONTOLOGY = URIRef("https://example.org/graph/ontology")

def simulate(source, output):
    planned = Graph().parse(source, format="json-ld" if source.suffix == ".jsonld" else None)
    targets = list(planned.query(TARGETS))
    if not targets:
        raise ValueError("No walls, doors or windows found on Level 1 or Level 2.")
    rng = Random(42)
    start = datetime(2026, 11, 10, 8, tzinfo=timezone.utc)
    labels = {SG.Wall: "wall", SG.Door: "door", SG.Window: "window"}
    detections = []
    for element, floor, kind in targets:
        if rng.random() < 0.25:
            continue
        for _ in range(rng.choice([1, 1, 2])):
            when = start + timedelta(days=rng.randint(0, 10), minutes=rng.randint(0, 599))
            label = labels[kind]
            if rng.random() < 0.07:
                label = rng.choice(sorted(set(labels.values()) - {label}))
            score = Decimal(rng.randint(55, 99)) / 100
            detections.append(Detection(f"obs_{len(detections)+1:03}", CAMERAS[str(floor)],
                                        element, label, score, when))
    ds = Dataset(default_union=True)          # queries without GRAPH see all graphs merged
    for prefix, ns in [("bot", BOT), ("sg", SG), ("inst", INST), ("sosa", SOSA), ("prov", PROV), ("time", TIME)]:
        ds.bind(prefix, ns)

    g_planned, g_observed = ds.graph(G_PLANNED), ds.graph(G_OBSERVED)
    g_derived, g_ontology = ds.graph(G_DERIVED), ds.graph(G_ONTOLOGY)
    for t in planned - tbox: g_planned.add(t)
    for t in tbox:    g_ontology.add(t)

    # --- the cameras (sensors AND provenance agents) ---
    for storey_label, cam in CAMERAS.items():
        c = INST[cam]
        g_observed.add((c, RDF.type, SG.Camera))
        g_observed.add((c, RDF.type, SOSA.Sensor))
        g_observed.add((c, RDF.type, PROV.Agent))
        g_observed.add((c, RDFS.label, Literal(f"{cam} watching {storey_label} (simulated)")))

    CLASS_OF = {"wall": SG.Wall, "door": SG.Door, "window": SG.Window}

    for r in detections:
        obs  = INST[r.obs_id]
        cam  = INST[r.camera]
        run  = INST[f"detection_run_{r.camera}_{r.timestamp:%Y%m%d}"]     # one CV run per camera per day
        ts   = Literal(r.timestamp.strftime("%Y-%m-%dT%H:%M:%SZ"), datatype=XSD.dateTime)
        inst = INST[f"instant_{r.obs_id}"]

        # SOSA: what was observed, by which sensor, with what result
        g_observed.add((obs, RDF.type, SOSA.Observation))
        g_observed.add((obs, SOSA.madeBySensor, cam))
        g_observed.add((obs, SOSA.hasFeatureOfInterest, r.element))
        g_observed.add((obs, SOSA.hasSimpleResult, Literal(r.detected)))
        g_observed.add((obs, SG.detectedClass, CLASS_OF[r.detected]))
        g_observed.add((obs, SG.confidence, Literal(str(r.confidence), datatype=XSD.decimal)))
        g_observed.add((obs, SOSA.resultTime, ts))
        g_observed.add((obs, SG.simulated, Literal(True)))

        # OWL-Time: the moment the scene was captured
        g_observed.add((obs, SOSA.phenomenonTime, inst))
        g_observed.add((inst, RDF.type, TIME.Instant))
        g_observed.add((inst, TIME.inXSDDateTimeStamp, Literal(str(ts), datatype=XSD.dateTimeStamp)))

        # PROV-O: which activity produced it, run by which agent, when
        g_observed.add((obs, PROV.wasGeneratedBy, run))
        g_observed.add((obs, PROV.generatedAtTime, ts))
        g_observed.add((run, RDF.type, PROV.Activity))
        g_observed.add((run, PROV.wasAssociatedWith, cam))


    for element, _, kind in targets:
        status = SG.Unconfirmed
        for obs in g_observed.subjects(SOSA.hasFeatureOfInterest, element):
            if g_observed.value(obs, SG.confidence).toPython() < THRESHOLD:
                continue
            g_derived.add((element, SG.evidence, obs))
            if g_observed.value(obs, SG.detectedClass) != kind:
                status = SG.Conflicting
            elif status != SG.Conflicting:
                status = SG.Confirmed
        g_derived.add((element, SG.status, status))
    rule = SG.matching_rule_v1
    g_derived.add((G_DERIVED, PROV.wasGeneratedBy, rule))
    g_derived.add((rule, RDF.type, PROV.Activity))
    for source_graph in (G_PLANNED, G_OBSERVED):
        g_derived.add((rule, PROV.used, source_graph))
    shapes = Graph().parse(Path(__file__).with_name("shapes.ttl"))
    conforms, _, report = validate(g_planned + g_observed + g_ontology, shacl_graph=shapes)
    if not conforms:
        raise ValueError(report)
    output.parent.mkdir(parents=True, exist_ok=True)
    ds.serialize(output, format="trig")
    print(f"Saved {len(detections)} simulated observations for {len(targets)} planned targets to {output}")


def show_evidence(path):
    dataset = Dataset()
    dataset.parse(path, format="trig")
    query = Path(__file__).with_name("confirmed_walls.rq").read_text()
    print("Simulated evidence on Level 2 after November 15, 2026 (UTC)")
    print("Wall GlobalId\tObservation\tCamera\tTime\tConfidence")
    for row in dataset.query(query):
        print("\t".join(map(str, row)))
