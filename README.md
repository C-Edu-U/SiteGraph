# SiteGraph

SiteGraph is an end-to-end example of integrating a local large language model (LLM) with Linked Building Data. It converts a Duplex apartment model into RDF, validates the building graph, adds simulated camera observations and lets you ask which building elements have supporting evidence.

```mermaid
flowchart LR
    IFC[IFC model] --> BOT[RDF building graph]
    BOT --> S[SHACL validation]
    S --> D[Named graphs in Oxigraph]
    O[Simulated observations] --> D
    Q[Question] --> L[Local LLM via Ollama]
    L -->|SPARQL| D
    D --> E[Element IDs and evidence]
```

## Run the demo

Use Python 3.12 in a virtual environment. On Windows PowerShell, run `python -m venv .venv` and `.\.venv\Scripts\Activate.ps1`. On macOS or Linux, run `python3.12 -m venv .venv` and `source .venv/bin/activate`. From the repository root:

```shell
python -m pip install .
python -m zipfile -e examples/duplex.zip data
sitegraph convert data/Duplex.ifc
sitegraph validate build/planned.ttl
sitegraph simulate build/planned.ttl
sitegraph ask "Which walls on Level 2 were confirmed after November 15, 2026?" --offline
```

The offline command runs the saved example query. It returns two walls with observations `obs_052` and `obs_076`, both recorded by simulated camera 2 on November 20 UTC.

![Terminal replay of validation and the offline evidence query](examples/demo.gif)

## Ask with a local LLM

With Docker Compose and Ollama running, load the graph and ask the same question in live mode:

```shell
ollama pull qwen2.5-coder:3b
docker compose up -d
sitegraph load build/sitegraph.trig
sitegraph ask "Which walls on Level 2 were confirmed after November 15, 2026?"
```

Oxigraph serves the graph on localhost port 7878. Ollama uses port 11434. Questions matching the example pattern use checked filters. Other questions use model-written SELECT queries, which can misinterpret a question. Inspect the returned IDs against the graph when evaluating an answer.

## What counts as evidence?

IFC GlobalIds link the plan to observations. BOT describes building topology, SOSA describes observations, and PROV-O and OWL-Time record their source and time. For each target, a matching detection with confidence of at least 0.80 confirms the element. A confident class mismatch takes precedence. An unconfirmed element has insufficient evidence to determine its status.

Run `python -m unittest discover -s tests -v` for the offline checks. Run `sitegraph validate build/planned.ttl --demo-broken` to see SHACL identify a missing GlobalId.

## License and data

SiteGraph code is available under the [MIT License](LICENSE). The bundled archive contains an unchanged copy of *Duplex Apartment Test Files*, BSI (2020), buildingSMART International, distributed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The demo converts that model to RDF and adds simulated observations. [Sample source](https://github.com/buildingsmart-community/Community-Sample-Test-Files/tree/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment)
