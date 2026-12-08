import ifcopenshell.util.element as ifc_util
from rdflib import Graph, Namespace, Literal
from rdflib.namespace import RDF, RDFS, XSD
BOT = Namespace("https://w3id.org/bot#")
SG    = Namespace("https://example.org/sitegraph#")      # our small vocabulary
SOSA  = Namespace("http://www.w3.org/ns/sosa/")
PROV  = Namespace("http://www.w3.org/ns/prov#")
TIME  = Namespace("http://www.w3.org/2006/time#")
INST  = Namespace("https://example.org/duplex/")          # where our building's instances live

PREFIXES = """
@prefix bot:  <https://w3id.org/bot#> .
@prefix sg:   <https://example.org/sitegraph#> .
@prefix sosa: <http://www.w3.org/ns/sosa/> .
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix xsd:  <http://www.w3.org/2001/XMLSchema#> .
"""

TBOX_TTL = PREFIXES + """
# --- element types: every one is a kind of bot:Element ---
sg:Wall        a owl:Class ; rdfs:subClassOf bot:Element ; rdfs:label "Wall" .
sg:Door        a owl:Class ; rdfs:subClassOf bot:Element ; rdfs:label "Door" .
sg:Window      a owl:Class ; rdfs:subClassOf bot:Element ; rdfs:label "Window" .
sg:Slab        a owl:Class ; rdfs:subClassOf bot:Element ; rdfs:label "Slab" .
sg:Roof        a owl:Class ; rdfs:subClassOf bot:Element ; rdfs:label "Roof" .
sg:Stair       a owl:Class ; rdfs:subClassOf bot:Element ; rdfs:label "Stair" .
sg:Beam        a owl:Class ; rdfs:subClassOf bot:Element ; rdfs:label "Beam" .
sg:Railing     a owl:Class ; rdfs:subClassOf bot:Element ; rdfs:label "Railing" .
sg:Covering    a owl:Class ; rdfs:subClassOf bot:Element ; rdfs:label "Covering" .
sg:Furniture   a owl:Class ; rdfs:subClassOf bot:Element ; rdfs:label "Furniture" .
sg:Footing     a owl:Class ; rdfs:subClassOf bot:Element ; rdfs:label "Footing" .
sg:OtherElement a owl:Class ; rdfs:subClassOf bot:Element ; rdfs:label "Other element" .

# --- sensors ---
sg:Camera a owl:Class ; rdfs:subClassOf sosa:Sensor ; rdfs:label "Site camera" .

# --- our own properties (with domain/range so a reasoner can use them) ---
sg:globalId      a owl:DatatypeProperty ; rdfs:range xsd:string  ; rdfs:comment "IFC GlobalId of the element" .
sg:ifcClass      a owl:DatatypeProperty ; rdfs:range xsd:string  ; rdfs:comment "Original IFC entity name" .
sg:elevation     a owl:DatatypeProperty ; rdfs:domain bot:Storey ; rdfs:range xsd:decimal .
sg:confidence    a owl:DatatypeProperty ; rdfs:domain sosa:Observation ; rdfs:range xsd:decimal .
sg:detectedClass a owl:ObjectProperty   ; rdfs:domain sosa:Observation .
sg:status        a owl:ObjectProperty   ; rdfs:domain bot:Element ; rdfs:range sg:Status .
sg:evidence      a owl:ObjectProperty   ; rdfs:domain bot:Element ; rdfs:range sosa:Observation .

# --- the three outcomes of the matching rule ---
sg:Status a owl:Class .
sg:Confirmed   a sg:Status ; rdfs:label "confirmed" .
sg:Unconfirmed a sg:Status ; rdfs:label "unconfirmed" .
sg:Conflicting a sg:Status ; rdfs:label "conflicting" .
"""

tbox = Graph().parse(data=TBOX_TTL, format="turtle")

def element_class(el):
    # Map an IFC element to our sg: class (order matters: check specific types first)
    mapping = [("IfcWall", SG.Wall), ("IfcDoor", SG.Door), ("IfcWindow", SG.Window),
               ("IfcSlab", SG.Slab), ("IfcRoof", SG.Roof), ("IfcStair", SG.Stair),
               ("IfcStairFlight", SG.Stair), ("IfcBeam", SG.Beam), ("IfcRailing", SG.Railing),
               ("IfcCovering", SG.Covering), ("IfcFurnishingElement", SG.Furniture),
               ("IfcFooting", SG.Footing)]
    for ifc_type, cls in mapping:
        if el.is_a(ifc_type):
            return cls
    return SG.OtherElement


def uri(entity):
    # The IFC GlobalId becomes the identity of the node: stable across exports
    return INST[entity.GlobalId]


def ifc_to_bot(model):
    g = Graph()
    for prefix, ns in [("bot", BOT), ("sg", SG), ("inst", INST)]:
        g.bind(prefix, ns)

    def describe(entity, cls, label):
        g.add((uri(entity), RDF.type, cls))
        g.add((uri(entity), RDFS.label, Literal(label)))
        g.add((uri(entity), SG.globalId, Literal(entity.GlobalId)))
        g.add((uri(entity), SG.ifcClass, Literal(entity.is_a())))

    # 1. Spatial structure ---------------------------------------------------
    site, building = model.by_type("IfcSite")[0], model.by_type("IfcBuilding")[0]
    describe(site, BOT.Site, site.Name or "Site")
    describe(building, BOT.Building, building.Name or "Building")
    g.add((uri(site), BOT.hasBuilding, uri(building)))

    for storey in model.by_type("IfcBuildingStorey"):
        describe(storey, BOT.Storey, storey.Name)
        g.add((uri(storey), SG.elevation, Literal(f"{storey.Elevation:.3f}", datatype=XSD.decimal)))
        g.add((uri(building), BOT.hasStorey, uri(storey)))

    for space in model.by_type("IfcSpace"):
        describe(space, BOT.Space, f"{space.Name} {space.LongName}")
        parent = ifc_util.get_aggregate(space)
        if parent and parent.is_a("IfcBuildingStorey"):
            g.add((uri(parent), BOT.hasSpace, uri(space)))

    # 2. Elements and where they are -----------------------------------------
    for el in model.by_type("IfcElement"):
        if el.is_a("IfcFeatureElementSubtraction"):          # openings are voids, not things
            continue
        describe(el, element_class(el), el.Name or el.is_a())
        container = ifc_util.get_container(el)
        if container is not None:
            g.add((uri(container), BOT.containsElement, uri(el)))

    # 3. Adjacency: which elements bound each space ------------------------
    for rel in model.by_type("IfcRelSpaceBoundary"):
        space, el = rel.RelatingSpace, rel.RelatedBuildingElement
        if space and el and space.is_a("IfcSpace") and not el.is_a("IfcFeatureElementSubtraction"):
            g.add((uri(space), BOT.adjacentElement, uri(el)))

    # 4. Hosting: wall -> opening -> door/window ----------------------------
    for rel in model.by_type("IfcRelFillsElement"):
        filler = rel.RelatedBuildingElement
        for voids in rel.RelatingOpeningElement.VoidsElements:
            g.add((uri(voids.RelatingBuildingElement), BOT.hostsElement, uri(filler)))

    return g



