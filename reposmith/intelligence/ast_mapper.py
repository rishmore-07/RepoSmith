"""Python AST extraction of modules, signatures, decorators, imports, and public APIs."""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path

from reposmith.intelligence.models import (
    ClassSymbol,
    FunctionSymbol,
    ImportEdge,
    ModuleSummary,
    ParameterInfo,
    PublicApiEntry,
    ReexportInfo,
    SignatureInfo,
)

_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        "tests",
        "test",
        "docs",
        "examples",
        "build",
        "dist",
    }
)


def discover_python_package(repo_root: Path) -> tuple[str, Path]:
    """Discover the primary Python package name and root directory in repo_root."""
    root = repo_root.resolve()
    pyproject = root / "pyproject.toml"
    configured_name: str | None = None
    if pyproject.is_file():
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        flit_name = data.get("tool", {}).get("flit", {}).get("module", {}).get("name")
        proj_name = data.get("project", {}).get("name")
        if isinstance(flit_name, str) and flit_name.strip():
            configured_name = flit_name.strip().replace("-", "_")
        elif isinstance(proj_name, str) and proj_name.strip():
            configured_name = proj_name.strip().replace("-", "_")

    search_roots = [root / "src", root]
    for base in search_roots:
        if not base.is_dir():
            continue
        if configured_name and (base / configured_name / "__init__.py").is_file():
            return configured_name, base / configured_name
        for child in sorted(base.iterdir()):
            if (
                child.is_dir()
                and child.name not in _IGNORED_DIRS
                and not child.name.startswith(".")
                and (child / "__init__.py").is_file()
            ):
                return child.name, child

    raise FileNotFoundError(f"No Python package with __init__.py found under {root}")


def _first_doc_line(node: ast.AST) -> str:
    doc = (
        ast.get_docstring(node)
        if isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        )
        else None
    )
    if not doc:
        return ""
    lines = [line.strip() for line in doc.strip().splitlines() if line.strip()]
    if not lines:
        return ""
    first = lines[0]
    return first[:200]


def _unparse_opt(node: ast.AST | None) -> str | None:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return None


def _extract_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> SignatureInfo:
    args = node.args
    params: list[ParameterInfo] = []

    pos_args = list(args.posonlyargs) + list(args.args)
    pos_defaults: list[ast.AST | None] = [None] * (len(pos_args) - len(args.defaults)) + list(
        args.defaults
    )
    posonly_count = len(args.posonlyargs)

    for idx, (arg, default) in enumerate(zip(pos_args, pos_defaults, strict=True)):
        kind = "positional_only" if idx < posonly_count else "positional_or_keyword"
        params.append(
            ParameterInfo(
                name=arg.arg,
                annotation=_unparse_opt(arg.annotation),
                default=_unparse_opt(default),
                kind=kind,
            )
        )

    if args.vararg is not None:
        params.append(
            ParameterInfo(
                name=args.vararg.arg,
                annotation=_unparse_opt(args.vararg.annotation),
                kind="var_positional",
            )
        )

    for kwarg, default in zip(args.kwonlyargs, args.kw_defaults, strict=True):
        params.append(
            ParameterInfo(
                name=kwarg.arg,
                annotation=_unparse_opt(kwarg.annotation),
                default=_unparse_opt(default),
                kind="keyword_only",
            )
        )

    if args.kwarg is not None:
        params.append(
            ParameterInfo(
                name=args.kwarg.arg,
                annotation=_unparse_opt(args.kwarg.annotation),
                kind="var_keyword",
            )
        )

    return_ann = _unparse_opt(node.returns)
    rendered_parts: list[str] = []
    for p in params:
        prefix = "*" if p.kind == "var_positional" else "**" if p.kind == "var_keyword" else ""
        part = f"{prefix}{p.name}"
        if p.annotation:
            part += f": {p.annotation}"
        if p.default is not None:
            part += f" = {p.default}"
        rendered_parts.append(part)

    ret_suffix = f" -> {return_ann}" if return_ann else ""
    rendered = f"({', '.join(rendered_parts)}){ret_suffix}"

    return SignatureInfo(
        parameters=params,
        return_annotation=return_ann,
        is_async=isinstance(node, ast.AsyncFunctionDef),
        rendered=rendered,
    )


def _extract_function(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    module_name: str,
    rel_file: str,
    qualname_prefix: str = "",
) -> FunctionSymbol:
    decorators = [ast.unparse(d) for d in node.decorator_list]
    qualname = f"{qualname_prefix}.{node.name}" if qualname_prefix else node.name
    return FunctionSymbol(
        name=node.name,
        qualname=qualname,
        module=module_name,
        file_path=rel_file,
        start_line=node.lineno,
        end_line=node.end_lineno or node.lineno,
        signature=_extract_signature(node),
        decorators=decorators,
        docstring_summary=_first_doc_line(node),
        is_public=not node.name.startswith("_"),
        is_property=any(
            d in {"property", "functools.cached_property", "cached_property"}
            for d in decorators
        ),
    )


def _is_type_checking_guard(test: ast.AST) -> bool:
    rendered = ast.unparse(test)
    return rendered == "TYPE_CHECKING" or rendered.endswith(".TYPE_CHECKING")


def _extract_all_strings(node: ast.AST) -> list[str]:
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return [
            elt.value
            for elt in node.elts
            if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
        ]
    return []


def _resolve_relative_import(
    source_module: str, is_pkg_init: bool, level: int, module: str | None
) -> str:
    parts = source_module.split(".")
    pkg_parts = parts if is_pkg_init else parts[:-1]
    ascend = max(0, level - 1)
    base_parts = pkg_parts[: len(pkg_parts) - ascend] if ascend <= len(pkg_parts) else []
    if module:
        return ".".join([*base_parts, module]) if base_parts else module
    return ".".join(base_parts)


def _module_name_for_file(file_path: Path, package_root: Path, package_name: str) -> str:
    rel = file_path.relative_to(package_root)
    parts = list(rel.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join([package_name, *parts]) if parts else package_name


def extract_module_summary(
    file_path: Path,
    repo_root: Path,
    package_root: Path,
    package_name: str,
) -> ModuleSummary:
    """Parse a single Python source file into a ModuleSummary."""
    source = file_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(file_path))
    rel_file = file_path.relative_to(repo_root).as_posix()
    module_name = _module_name_for_file(file_path, package_root, package_name)
    is_pkg_init = file_path.name == "__init__.py"

    all_exports: list[str] = []
    reexports: list[ReexportInfo] = []
    classes: list[ClassSymbol] = []
    functions: list[FunctionSymbol] = []
    imports: list[ImportEdge] = []
    constants: list[str] = []

    def visit_statements(stmts: list[ast.stmt], *, in_type_checking: bool) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.If) and _is_type_checking_guard(stmt.test):
                visit_statements(stmt.body, in_type_checking=True)
                visit_statements(stmt.orelse, in_type_checking=in_type_checking)
                continue

            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    imports.append(
                        ImportEdge(
                            source_module=module_name,
                            target_module=alias.name,
                            imported_names=[alias.asname or alias.name],
                            is_relative=False,
                            is_type_checking_only=in_type_checking,
                        )
                    )
            elif isinstance(stmt, ast.ImportFrom):
                target = (
                    _resolve_relative_import(module_name, is_pkg_init, stmt.level, stmt.module)
                    if stmt.level > 0
                    else (stmt.module or "")
                )
                names = [alias.name for alias in stmt.names]
                imports.append(
                    ImportEdge(
                        source_module=module_name,
                        target_module=target,
                        imported_names=names,
                        is_relative=stmt.level > 0,
                        is_type_checking_only=in_type_checking,
                    )
                )
                if is_pkg_init and not in_type_checking:
                    for alias in stmt.names:
                        if alias.asname == alias.name or alias.asname is not None:
                            reexports.append(
                                ReexportInfo(
                                    exported_name=alias.asname or alias.name,
                                    source_module=target,
                                    source_symbol=alias.name,
                                )
                            )
            elif isinstance(stmt, ast.ClassDef):
                methods = [
                    _extract_function(
                        item,
                        module_name=module_name,
                        rel_file=rel_file,
                        qualname_prefix=stmt.name,
                    )
                    for item in stmt.body
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                ]
                class_attrs: list[str] = []
                for item in stmt.body:
                    if isinstance(item, ast.Assign):
                        for assign_target in item.targets:
                            if (
                                isinstance(assign_target, ast.Name)
                                and not assign_target.id.startswith("_")
                            ):
                                class_attrs.append(assign_target.id)
                    elif (
                        isinstance(item, ast.AnnAssign)
                        and isinstance(item.target, ast.Name)
                        and not item.target.id.startswith("_")
                    ):
                        class_attrs.append(item.target.id)

                classes.append(
                    ClassSymbol(
                        name=stmt.name,
                        qualname=stmt.name,
                        module=module_name,
                        file_path=rel_file,
                        start_line=stmt.lineno,
                        end_line=stmt.end_lineno or stmt.lineno,
                        bases=[ast.unparse(b) for b in stmt.bases],
                        decorators=[ast.unparse(d) for d in stmt.decorator_list],
                        docstring_summary=_first_doc_line(stmt),
                        methods=methods,
                        class_attributes=class_attrs,
                        is_public=not stmt.name.startswith("_"),
                    )
                )
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append(
                    _extract_function(stmt, module_name=module_name, rel_file=rel_file)
                )
            elif isinstance(stmt, ast.Assign):
                for assign_target in stmt.targets:
                    if isinstance(assign_target, ast.Name):
                        if assign_target.id == "__all__":
                            all_exports.extend(_extract_all_strings(stmt.value))
                        elif not assign_target.id.startswith("_"):
                            constants.append(assign_target.id)
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                if stmt.target.id == "__all__" and stmt.value is not None:
                    all_exports.extend(_extract_all_strings(stmt.value))
                elif not stmt.target.id.startswith("_"):
                    constants.append(stmt.target.id)

    visit_statements(tree.body, in_type_checking=False)

    return ModuleSummary(
        module_name=module_name,
        file_path=rel_file,
        line_count=len(source.splitlines()),
        docstring_summary=_first_doc_line(tree),
        all_exports=all_exports,
        reexports=reexports,
        classes=classes,
        functions=functions,
        imports=imports,
        top_level_constants=constants,
    )


def map_repository_ast(repo_root: Path) -> tuple[str, list[ModuleSummary]]:
    """Extract ModuleSummary records for every Python file in the primary package."""
    package_name, package_root = discover_python_package(repo_root)
    py_files = sorted(
        p for p in package_root.rglob("*.py") if "__pycache__" not in p.parts
    )
    modules = [
        extract_module_summary(py_file, repo_root, package_root, package_name)
        for py_file in py_files
    ]
    return package_name, modules


def discover_public_api(
    package_name: str, modules: list[ModuleSummary]
) -> list[PublicApiEntry]:
    """Discover the repository's public API from package exports and public modules."""
    by_module = {m.module_name: m for m in modules}
    symbol_lookup: dict[tuple[str, str], tuple[str, str, int, int, str | None, str]] = {}

    for mod in modules:
        for cls in mod.classes:
            symbol_lookup[(mod.module_name, cls.name)] = (
                "class",
                mod.file_path,
                cls.start_line,
                cls.end_line,
                f"class {cls.name}({', '.join(cls.bases)})" if cls.bases else f"class {cls.name}",
                cls.docstring_summary,
            )
        for fn in mod.functions:
            symbol_lookup[(mod.module_name, fn.name)] = (
                "function",
                mod.file_path,
                fn.start_line,
                fn.end_line,
                f"def {fn.name}{fn.signature.rendered}",
                fn.docstring_summary,
            )
        for const in mod.top_level_constants:
            symbol_lookup[(mod.module_name, const)] = (
                "constant",
                mod.file_path,
                1,
                1,
                None,
                "",
            )

    entries: list[PublicApiEntry] = []
    seen_public_names: set[str] = set()

    root_mod = by_module.get(package_name)
    if root_mod is not None:
        # 1. Explicit re-exports (e.g. `from .core import Command as Command`)
        for reexp in root_mod.reexports:
            public_name = f"{package_name}.{reexp.exported_name}"
            if public_name in seen_public_names:
                continue
            resolved = symbol_lookup.get((reexp.source_module, reexp.source_symbol))
            if resolved is None:
                continue
            kind, fpath, start_line, end_line, sig, doc = resolved
            entries.append(
                PublicApiEntry(
                    public_name=public_name,
                    short_name=reexp.exported_name,
                    kind=kind,
                    defined_in_module=reexp.source_module,
                    defined_in_file=fpath,
                    start_line=start_line,
                    end_line=end_line,
                    signature=sig,
                    docstring_summary=doc,
                    exported_via="package_reexport",
                )
            )
            seen_public_names.add(public_name)

        # 2. __all__ exports defined directly in root __init__.py or imported
        for name in root_mod.all_exports:
            public_name = f"{package_name}.{name}"
            if public_name in seen_public_names:
                continue
            resolved = symbol_lookup.get((package_name, name))
            if resolved is not None:
                kind, fpath, start_line, end_line, sig, doc = resolved
                entries.append(
                    PublicApiEntry(
                        public_name=public_name,
                        short_name=name,
                        kind=kind,
                        defined_in_module=package_name,
                        defined_in_file=fpath,
                        start_line=start_line,
                        end_line=end_line,
                        signature=sig,
                        docstring_summary=doc,
                        exported_via="__all__",
                    )
                )
                seen_public_names.add(public_name)

    # 3. Public symbols in non-private modules not already surfaced at root
    for mod in modules:
        segments = mod.module_name.split(".")[1:]
        if any(seg.startswith("_") for seg in segments):
            continue
        for cls in mod.classes:
            if not cls.is_public:
                continue
            fq = f"{mod.module_name}.{cls.name}"
            root_fq = f"{package_name}.{cls.name}"
            if root_fq in seen_public_names or fq in seen_public_names:
                continue
            entries.append(
                PublicApiEntry(
                    public_name=fq,
                    short_name=cls.name,
                    kind="class",
                    defined_in_module=mod.module_name,
                    defined_in_file=mod.file_path,
                    start_line=cls.start_line,
                    end_line=cls.end_line,
                    signature=(
                    f"class {cls.name}({', '.join(cls.bases)})"
                    if cls.bases
                    else f"class {cls.name}"
                ),
                    docstring_summary=cls.docstring_summary,
                    exported_via="module_public",
                )
            )
            seen_public_names.add(fq)

        for fn in mod.functions:
            if not fn.is_public:
                continue
            fq = f"{mod.module_name}.{fn.name}"
            root_fq = f"{package_name}.{fn.name}"
            if root_fq in seen_public_names or fq in seen_public_names:
                continue
            entries.append(
                PublicApiEntry(
                    public_name=fq,
                    short_name=fn.name,
                    kind="function",
                    defined_in_module=mod.module_name,
                    defined_in_file=mod.file_path,
                    start_line=fn.start_line,
                    end_line=fn.end_line,
                    signature=f"def {fn.name}{fn.signature.rendered}",
                    docstring_summary=fn.docstring_summary,
                    exported_via="module_public",
                )
            )
            seen_public_names.add(fq)

    return sorted(entries, key=lambda e: e.public_name)
