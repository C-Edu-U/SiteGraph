import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

from rdflib import Dataset
from rdflib.plugins.sparql.parser import parseQuery
from rdflib.plugins.sparql.parserutils import CompValue
from pyparsing import ParseBaseException, ParseResults

ENDPOINT = "http://127.0.0.1:7878"
MODEL = "qwen2.5-coder:3b"
FEATURED = "Which walls on Level 2 were confirmed after November 15, 2026?"
TEMPLATE = Path(__file__).with_name("confirmed_walls.rq")
PATTERN = re.compile(
    r"Which (walls|doors|windows) on (Level [12]) were confirmed "
    r"(?:by the camera )?after ([A-Za-z]+ \d{1,2}, \d{4})\??", re.I
)


def generate(prompt, structured=False):
    body = dict(model=MODEL, prompt=prompt, stream=False, options={"temperature": 0})
    if structured:
        body["format"] = "json"
    req = Request("http://127.0.0.1:11434/api/generate", json.dumps(body).encode(),
                  {"Content-Type": "application/json"})
    with urlopen(req, timeout=180) as response:
        return json.load(response)["response"]


def local_select(query):
    parsed = parseQuery(query)
    if parsed[1].name != "SelectQuery":
        raise ValueError("Expected a SELECT query.")
    def inspect(node):
        if isinstance(node, CompValue):
            if node.name in {"ServiceGraphPattern", "DatasetClause"}:
                raise ValueError("Only local named graphs are supported.")
            for item in node.values():
                inspect(item)
        elif isinstance(node, (list, tuple, ParseResults)):
            for item in node:
                inspect(item)
    inspect(parsed)


def retrieve(query):
    local_select(query)
    req = Request(ENDPOINT + "/query", query.encode(), {
        "Content-Type": "application/sparql-query", "Accept": "application/sparql-results+json"})
    with urlopen(req, timeout=30) as response:
        return json.load(response)


def ask(question, offline, dataset):
    template = TEMPLATE.read_text()
    if offline:
        if question.strip().casefold().rstrip("?") != FEATURED.casefold().rstrip("?"):
            raise ValueError("Offline mode supports the featured question only: " + FEATURED)
        graph = Dataset()
        graph.parse(dataset, format="trig")
        print("Offline demo | simulated camera evidence")
        result = graph.query(template)
        print("\t".join(map(str, result.vars)))
        rows = list(result)
        for row in rows:
            print("\t".join(map(str, row)))
        if not rows:
            print("No matching evidence.")
        return

    match = PATTERN.fullmatch(question.strip())
    if match:
        kind, level, day = match.groups()
        lower = datetime.strptime(day.title(), "%B %d, %Y") + timedelta(days=1)
        expected = {"kind": kind[:-1].title(), "level": level.title(),
                    "since": lower.strftime("%Y-%m-%dT00:00:00Z")}
        prompt = ("Extract JSON keys kind (Wall, Door or Window), level (Level 1 or Level 2), "
                  "and since (midnight UTC the NEXT day, YYYY-MM-DDT00:00:00Z). " + question)
        fields = json.loads(generate(prompt, structured=True))
        if fields != expected:
            print("Using the filters explicitly stated in the question.")
            fields = expected
        query = template.replace("sg:Wall", "sg:" + fields["kind"]).replace(
            '"Level 2"', json.dumps(fields["level"])).replace(
            "2026-11-16T00:00:00Z", fields["since"]).replace("?wallId", "?elementId")
        result = retrieve(query)
    else:
        prompt = ("Write one local SPARQL SELECT in a fenced sparql block. Use GRAPH blocks. "
                  "Use the prefixes and schema in this example. Status values include sg:Confirmed, "
                  "sg:Unconfirmed, sg:Conflicting. Element types include sg:Wall, sg:Door, sg:Window. "
                  "Inventory example: SELECT (COUNT(DISTINCT ?e) AS ?count) WHERE { GRAPH <https://example.org/graph/planned> { ?e a <https://example.org/sitegraph#Door> } }. Adapt class Door to the requested class. Use only constraints requested in the question. For a planned inventory count, query only the planned graph and COUNT(DISTINCT ?element) by rdf:type. Do not restrict floor, status, date or evidence unless requested. Include element and observation IDs when applicable. Example:\n" + template +
                  "\nQuestion: " + question)
        for attempt in range(2):
            answer = generate(prompt)
            block = re.search(r"```(?:sparql)?\s*(.*?)```", answer, re.S | re.I)
            query = block.group(1).strip() if block else answer.strip()
            try:
                result = retrieve(query)
                break
            except (ValueError, OSError, ParseBaseException) as error:
                if attempt:
                    raise
                prompt += f"\nPrevious response: {answer}\nQuery error: {error}. Correct it."
    print("SiteGraph | simulated site dataset")
    columns = result["head"]["vars"]
    print("\t".join(columns))
    for row in result["results"]["bindings"]:
        print("\t".join(row.get(col, {}).get("value", "") for col in columns))
    if not result["results"]["bindings"]:
        print("No matching evidence.")


def load_dataset(path):
    req = Request(ENDPOINT + "/store", path.read_bytes(), {"Content-Type": "application/trig"}, method="POST")
    with urlopen(req, timeout=60):
        print(f"Loaded {path} into Oxigraph.")



