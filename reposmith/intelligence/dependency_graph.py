"""Module dependency graph construction and architectural component clustering."""

from __future__ import annotations

from collections import defaultdict

from reposmith.intelligence.models import (
    ComponentCluster,
    DependencyGraph,
    ModuleSummary,
    PublicApiEntry,
)


def _resolve_internal_target(target: str, known_modules: set[str]) -> str | None:
    if target in known_modules:
        return target
    # Handle `from click.core import Command` where target is module or parent module
    parts = target.split(".")
    while len(parts) > 1:
        parts.pop()
        candidate = ".".join(parts)
        if candidate in known_modules:
            return candidate
    return None


def _component_label(module_name: str, mod_by_name: dict[str, ModuleSummary]) -> str:
    """Derive a clean component name from package structure and private-helper coupling."""
    parts = module_name.split(".")
    if len(parts) == 1:
        return "package_root"
    if len(parts) >= 3:
        return parts[1]
    leaf = parts[1]
    return leaf


def build_dependency_graph(
    modules: list[ModuleSummary],
    public_api: list[PublicApiEntry],
) -> DependencyGraph:
    """Build directed internal module dependency graph and architectural components."""
    mod_by_name = {m.module_name: m for m in modules}
    known = set(mod_by_name)

    edge_set: set[tuple[str, str]] = set()
    in_degree: dict[str, int] = {m: 0 for m in known}
    out_degree: dict[str, int] = {m: 0 for m in known}
    reverse_importers: dict[str, list[str]] = defaultdict(list)

    for mod in modules:
        for imp in mod.imports:
            target = _resolve_internal_target(imp.target_module, known)
            if target is not None and target != mod.module_name:
                edge = (mod.module_name, target)
                if edge not in edge_set:
                    edge_set.add(edge)
                    out_degree[mod.module_name] += 1
                    in_degree[target] += 1
                    reverse_importers[target].append(mod.module_name)

    edges = sorted(edge_set)

    # Cluster private helper modules (`_foo`) with their strongest non-root public importer.
    module_to_component: dict[str, str] = {}
    for mod in modules:
        parts = mod.module_name.split(".")
        leaf = parts[-1]
        if len(parts) == 1:
            module_to_component[mod.module_name] = "package_root"
        elif leaf.startswith("_"):
            importers = [
                imp
                for imp in sorted(reverse_importers.get(mod.module_name, []))
                if len(imp.split(".")) > 1 and not imp.split(".")[-1].startswith("_")
            ]
            if importers:
                # Prefer importer sharing stem prefix (e.g. _termui_impl -> termui)
                stem = leaf.lstrip("_").split("_")[0]
                stem_match = [i for i in importers if stem and stem in i.split(".")[-1]]
                chosen = stem_match[0] if stem_match else importers[0]
                module_to_component[mod.module_name] = _component_label(chosen, mod_by_name)
            else:
                module_to_component[mod.module_name] = "internal_compat"
        else:
            module_to_component[mod.module_name] = _component_label(mod.module_name, mod_by_name)

    comp_modules: dict[str, list[str]] = defaultdict(list)
    for mod_name, comp_name in sorted(module_to_component.items()):
        comp_modules[comp_name].append(mod_name)

    api_by_module: dict[str, list[PublicApiEntry]] = defaultdict(list)
    for entry in public_api:
        api_by_module[entry.defined_in_module].append(entry)

    components: list[ComponentCluster] = []
    for comp_name, mod_list in sorted(comp_modules.items()):
        comp_set = set(mod_list)
        internal_deps: set[str] = set()
        external_dependents: set[str] = set()
        for src, dst in edges:
            src_comp = module_to_component[src]
            dst_comp = module_to_component[dst]
            if src in comp_set and dst_comp != comp_name:
                internal_deps.add(dst_comp)
            if dst in comp_set and src_comp != comp_name:
                external_dependents.add(src_comp)

        comp_apis = [e for m in mod_list for e in api_by_module.get(m, [])]
        doc_parts = [
            mod_by_name[m].docstring_summary
            for m in mod_list
            if mod_by_name[m].docstring_summary
        ]
        if not doc_parts:
            symbol_names: list[str] = []
            for m in mod_list:
                symbol_names.extend(c.name for c in mod_by_name[m].classes if c.is_public)
                symbol_names.extend(f.name for f in mod_by_name[m].functions if f.is_public)
            role_summary = (
                f"Defines {', '.join(symbol_names[:5])}"
                if symbol_names
                else f"Modules: {', '.join(mod_list)}"
            )
        else:
            role_summary = doc_parts[0]

        key_symbols = [e.short_name for e in comp_apis[:8]]
        if not key_symbols:
            for m in mod_list:
                key_symbols.extend(c.name for c in mod_by_name[m].classes[:4])
                key_symbols.extend(f.name for f in mod_by_name[m].functions[:4])

        components.append(
            ComponentCluster(
                component_name=comp_name,
                modules=sorted(mod_list),
                role_summary=role_summary,
                public_api_count=len(comp_apis),
                internal_dependencies=sorted(internal_deps),
                external_dependents=sorted(external_dependents),
                key_symbols=key_symbols[:8],
            )
        )

    return DependencyGraph(
        nodes=sorted(known),
        edges=edges,
        in_degree=in_degree,
        out_degree=out_degree,
        components=components,
    )
