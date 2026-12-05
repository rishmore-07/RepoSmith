"""Evidence-grounded, non-hardcoded feature opportunity discovery."""

from __future__ import annotations

import hashlib
from collections import defaultdict

from reposmith.intelligence.models import (
    ClassSymbol,
    DependencyGraph,
    DocumentationInventory,
    FeatureOpportunity,
    ModuleSummary,
    NoveltyStatus,
    PublicApiEntry,
    TestMapping,
)
from reposmith.intelligence.novelty import check_feature_novelty


def _short_id(seed: str) -> str:
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:10]


def _component_for_module(module_name: str, graph: DependencyGraph) -> str:
    for comp in graph.components:
        if module_name in comp.modules:
            return comp.component_name
    return module_name.split(".")[-1]


def _method_names(cls: ClassSymbol) -> set[str]:
    return {m.name for m in cls.methods}


def _init_params(cls: ClassSymbol) -> set[str]:
    for m in cls.methods:
        if m.name == "__init__":
            return {p.name for p in m.signature.parameters}
    return set()


def _is_exception_class(
    cls: ClassSymbol, classes_by_name: dict[str, ClassSymbol]
) -> bool:
    visited: set[str] = set()
    stack = [cls.name, *(b.split(".")[-1].split("[")[0].strip() for b in cls.bases)]
    while stack:
        current = stack.pop()
        if not current or current in visited:
            continue
        visited.add(current)
        if current in {"Exception", "BaseException"} or current.endswith(("Error", "Exception")):
            return True
        parent = classes_by_name.get(current)
        if parent is not None:
            stack.extend(b.split(".")[-1].split("[")[0].strip() for b in parent.bases)
    return False


def _related_tests_for(
    module_name: str, symbol_names: list[str], package_name: str, test_mapping: TestMapping
) -> list[str]:
    tests: list[str] = []
    for sym in symbol_names:
        tests.extend(test_mapping.symbol_to_tests.get(f"{package_name}.{sym}", [])[:4])
        tests.extend(test_mapping.symbol_to_tests.get(f"{module_name}.{sym}", [])[:4])
    if not tests:
        tests.extend(test_mapping.source_to_tests.get(module_name, [])[:5])
    return sorted(set(tests))[:8]


def discover_feature_opportunities(
    *,
    package_name: str,
    modules: list[ModuleSummary],
    public_api: list[PublicApiEntry],
    dependency_graph: DependencyGraph,
    test_mapping: TestMapping,
    documentation: DocumentationInventory,
    max_opportunities: int = 10,
) -> list[FeatureOpportunity]:
    """Discover grounded, novel feature opportunities from AST/graph hotspots."""
    subclasses_by_base: dict[str, list[ClassSymbol]] = defaultdict(list)
    public_classes: list[ClassSymbol] = []
    classes_by_name: dict[str, ClassSymbol] = {}
    for mod in modules:
        for cls in mod.classes:
            classes_by_name[cls.name] = cls
            if not cls.is_public:
                continue
            public_classes.append(cls)
            for base in cls.bases:
                base_short = base.split(".")[-1].split("[")[0].strip()
                if base_short:
                    subclasses_by_base[base_short].append(cls)

    candidates: list[FeatureOpportunity] = []

    def try_add(
        *,
        title: str,
        summary: str,
        proposed_ids: list[str],
        target_module: str,
        target_symbols: list[str],
        extension_kind: str,
        rationale: str,
        evidence_paths: list[str],
        complexity_score: float,
        confidence_score: float,
    ) -> None:
        novelty = check_feature_novelty(
            title=title,
            summary=summary,
            proposed_identifiers=proposed_ids,
            modules=modules,
            public_api=public_api,
            documentation=documentation,
            test_mapping=test_mapping,
        )
        if novelty.status == NoveltyStatus.ALREADY_EXISTS:
            return
        comp = _component_for_module(target_module, dependency_graph)
        tests = _related_tests_for(target_module, target_symbols, package_name, test_mapping)
        candidates.append(
            FeatureOpportunity(
                opportunity_id=f"opp-{_short_id(f'{target_module}:{title}')}",
                title=title,
                target_component=comp,
                target_module=target_module,
                target_symbols=target_symbols,
                extension_kind=extension_kind,
                rationale=rationale,
                evidence_paths=evidence_paths,
                related_tests=tests,
                complexity_score=round(complexity_score, 2),
                confidence_score=round(confidence_score, 2),
                novelty=novelty,
            )
        )

    # 1. Extensible class hierarchies (ABCs / base classes with >= 2 subclasses)
    for base_name, subs in sorted(
        subclasses_by_base.items(), key=lambda kv: (-len(kv[1]), kv[0])
    ):
        if len(subs) < 2:
            continue
        base_cls = next((c for c in public_classes if c.name == base_name), None)
        if base_cls is None:
            continue
        sub_names = [s.name for s in subs[:5]]
        pub_methods = sorted(m for m in _method_names(base_cls) if not m.startswith("_"))[:5]
        ev = [f"{base_cls.file_path}:{base_cls.start_line}-{base_cls.end_line}"]
        ev.extend(f"{s.file_path}:{s.start_line}" for s in subs[:2])

        if _is_exception_class(base_cls, classes_by_name):
            try_add(
                title=f"Add structured diagnostic payload serialization to {base_cls.name}",
                summary=(
                    f"Expose machine-readable error metadata across {base_cls.name} "
                    f"subclasses ({', '.join(sub_names)})."
                ),
                proposed_ids=["to_diagnostic_dict", "error_code"],
                target_module=base_cls.module,
                target_symbols=[base_cls.name, *sub_names[:2]],
                extension_kind="error_serialization",
                rationale=(
                    f"{base_cls.name} anchors {len(subs)} subclasses ({', '.join(sub_names)}) "
                    f"with methods {pub_methods}; structured diagnostics help automated callers."
                ),
                evidence_paths=ev,
                complexity_score=0.48,
                confidence_score=0.83,
            )
            continue

        try_add(
            title=f"Add schema introspection descriptor to {base_cls.name} hierarchy",
            summary=(
                f"Expose a structured capability/schema contract across {base_cls.name} "
                f"and subclasses ({', '.join(sub_names)})."
            ),
            proposed_ids=["describe_schema", "schema_spec"],
            target_module=base_cls.module,
            target_symbols=[base_cls.name, *sub_names[:2]],
            extension_kind="hierarchy_schema",
            rationale=(
                f"{base_cls.name} has {len(subs)} subclasses ({', '.join(sub_names)}) with "
                f"methods {pub_methods}; uniform schema export enables declarative inspection."
            ),
            evidence_paths=ev,
            complexity_score=0.55,
            confidence_score=0.86,
        )
        try_add(
            title=f"Support resolution/fallback hook on {base_cls.name}",
            summary=(
                f"Extend {base_cls.name} with a composable fallback transformation hook "
                "respected across subclasses."
            ),
            proposed_ids=["fallback_transform", "alias_map"],
            target_module=base_cls.module,
            target_symbols=[base_cls.name, *sub_names[:2]],
            extension_kind="resolution_hook",
            rationale=(
                f"{base_cls.name} anchors a {len(subs)}-subclass hierarchy in {base_cls.module}; "
                "a fallback hook enables custom resolution without subclass proliferation."
            ),
            evidence_paths=ev,
            complexity_score=0.58,
            confidence_score=0.81,
        )

    # 2. High-centrality or rich-parameter classes (trait-matched probes, never raw errors)
    ranked_classes = sorted(
        (c for c in public_classes if not _is_exception_class(c, classes_by_name)),
        key=lambda c: (
            -(
                dependency_graph.in_degree.get(c.module, 0) * 2
                + len(c.methods)
                + len(_init_params(c))
            ),
            c.module,
            c.name,
        ),
    )
    for cls in ranked_classes[:12]:
        params = sorted(p for p in _init_params(cls) if p not in {"self", "args", "kwargs"})
        methods = _method_names(cls)
        pub_methods = sorted(m for m in methods if not m.startswith("_"))[:6]
        if len(params) < 2 and len(pub_methods) < 3:
            continue
        ev = [f"{cls.file_path}:{cls.start_line}-{cls.end_line}"]

        if any(m in methods for m in ("invoke", "main", "make_context")):
            try_add(
                title=f"Add pre/post execution observer hooks to {cls.name}",
                summary=f"Allow registering structured lifecycle observers on {cls.name}.",
                proposed_ids=["lifecycle_hooks", "register_observer"],
                target_module=cls.module,
                target_symbols=[cls.name],
                extension_kind="execution_lifecycle_hook",
                rationale=(
                    f"{cls.name} in {cls.module} coordinates execution via {pub_methods} "
                    f"and {len(params)} init parameters ({', '.join(params[:5])})."
                ),
                evidence_paths=ev,
                complexity_score=0.64,
                confidence_score=0.85,
            )

        if any("format" in m or "write" in m or "render" in m for m in methods):
            try_add(
                title=f"Add structured JSON/tree output mode to {cls.name}",
                summary=f"Support machine-readable structured rendering on {cls.name}.",
                proposed_ids=["structured_output", "render_json"],
                target_module=cls.module,
                target_symbols=[cls.name],
                extension_kind="structured_formatting",
                rationale=(
                    f"{cls.name} ({cls.file_path}:{cls.start_line}) exposes rendering methods "
                    f"{pub_methods}; structured output enables automated downstream inspection."
                ),
                evidence_paths=ev,
                complexity_score=0.52,
                confidence_score=0.84,
            )

        if len(params) >= 4:
            try_add(
                title=f"Add declarative cross-parameter constraint rules on {cls.name}",
                summary=(
                    f"Support conditional or mutually exclusive constraint validation "
                    f"evaluated by {cls.name}."
                ),
                proposed_ids=["exclusive_group", "constraint_rule"],
                target_module=cls.module,
                target_symbols=[cls.name],
                extension_kind="declarative_constraint",
                rationale=(
                    f"{cls.name} ({cls.file_path}:{cls.start_line}) manages {len(params)} "
                    f"init params ({', '.join(params[:6])}); declarative rules reduce manual "
                    "callback boilerplate."
                ),
                evidence_paths=ev,
                complexity_score=0.62,
                confidence_score=0.82,
            )

    # 3. Public module functions with rich parameters (decorators / utilities / terminal UI)
    for mod in modules:
        if mod.module_name == package_name or mod.module_name.split(".")[-1].startswith("_"):
            continue
        rich_fns = [
            f for f in mod.functions if f.is_public and len(f.signature.parameters) >= 3
        ]
        if not rich_fns:
            continue
        top_fn = max(rich_fns, key=lambda f: len(f.signature.parameters))
        param_list = [
            p.name for p in top_fn.signature.parameters if p.name not in {"args", "kwargs"}
        ][:6]
        ev = [f"{top_fn.file_path}:{top_fn.start_line}-{top_fn.end_line}"]
        in_deg = dependency_graph.in_degree.get(mod.module_name, 0)
        try_add(
            title=f"Extend {mod.module_name}.{top_fn.name} with configurable policy hook",
            summary=(
                f"Add a structured predicate/policy option to {top_fn.name} while "
                "preserving existing defaults."
            ),
            proposed_ids=["policy_hook", "predicate_validator"],
            target_module=mod.module_name,
            target_symbols=[top_fn.name],
            extension_kind="function_policy_option",
            rationale=(
                f"{mod.module_name}.{top_fn.name} accepts {len(top_fn.signature.parameters)} "
                f"parameters ({', '.join(param_list)}) and has in-degree {in_deg}."
            ),
            evidence_paths=ev,
            complexity_score=0.45,
            confidence_score=0.78,
        )

    # Select diverse opportunities across BOTH component AND extension_kind
    candidates.sort(
        key=lambda o: (
            0 if o.novelty.status == NoveltyStatus.NOVEL else 1,
            -o.confidence_score,
            o.target_component,
            o.title,
        )
    )

    selected: list[FeatureOpportunity] = []
    used_components: set[str] = set()
    used_kinds: set[str] = set()

    # Pass 1: unique component AND unique extension_kind
    for opp in candidates:
        if opp.target_component not in used_components and opp.extension_kind not in used_kinds:
            selected.append(opp)
            used_components.add(opp.target_component)
            used_kinds.add(opp.extension_kind)
            if len(selected) >= max_opportunities:
                return selected

    # Pass 2: cover remaining distinct components
    for opp in candidates:
        if opp in selected:
            continue
        if opp.target_component not in used_components:
            selected.append(opp)
            used_components.add(opp.target_component)
            if len(selected) >= max_opportunities:
                return selected

    # Pass 3: fill remaining slots without repeating (module, extension_kind)
    seen_pairs = {(o.target_module, o.extension_kind) for o in selected}
    for opp in candidates:
        if opp in selected:
            continue
        pair = (opp.target_module, opp.extension_kind)
        if pair in seen_pairs:
            continue
        selected.append(opp)
        seen_pairs.add(pair)
        if len(selected) >= max_opportunities:
            break

    return selected
