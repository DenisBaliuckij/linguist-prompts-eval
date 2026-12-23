from lpeval.manifest import Manifest
from lpeval.plan import downstream, order, select


def M(name, applies=("*",), consumes=(), produces=(), llm=False):
    return Manifest(name=name, path="/x/" + name, needs_llm=llm, applies_to=list(applies),
                    command=["true"], consumes=list(consumes), produces=list(produces))


def test_applies_to_star_and_kinds():
    ms = [M("all"), M("lem", applies=["lemmatizer"]), M("onto", applies=["ontology"])]
    assert [m.name for m in select(ms, {"lemmatizer"}, no_llm=False)] == ["all", "lem"]
    assert [m.name for m in select(ms, {"lemmatizer", "ontology"}, no_llm=False)] == ["all", "lem", "onto"]


def test_no_llm_drops_with_llm():
    ms = [M("gen", llm=True, produces=["a"]), M("score", consumes=["a"])]
    assert [m.name for m in select(ms, {"lemmatizer"}, no_llm=True)] == ["score"]


def test_topological_order():
    ms = [M("c", consumes=["b"]), M("a", produces=["a"]), M("b", consumes=["a"], produces=["b"]), M("z")]
    assert [m.name for m in order(ms)] == ["a", "z", "b", "c"]


def test_order_ignores_keys_nobody_produces():
    ms = [M("needs-user", consumes=["artifact.lemmatizer"]), M("a")]
    assert [m.name for m in order(ms)] == ["a", "needs-user"]


def test_downstream_closure():
    ms = [M("gen", produces=["art"]), M("score", consumes=["art"], produces=["q"]),
          M("uni", consumes=["q"]), M("other")]
    assert downstream(ms, "gen") == ["score", "uni"]
    assert downstream(ms, "other") == []
