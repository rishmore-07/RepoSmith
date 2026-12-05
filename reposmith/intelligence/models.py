"""Structured Pydantic schemas for the Repository Intelligence Engine."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from reposmith.schemas import RepositorySnapshot


class NoveltyStatus(StrEnum):
    """Classification of a proposed feature against existing code and docs."""

    NOVEL = "NOVEL"
    PARTIAL_OVERLAP = "PARTIAL_OVERLAP"
    ALREADY_EXISTS = "ALREADY_EXISTS"


class ParameterInfo(BaseModel):
    """Extracted Python callable parameter."""

    name: str
    annotation: str | None = None
    default: str | None = None
    kind: str = "positional_or_keyword"


class SignatureInfo(BaseModel):
    """Extracted callable signature."""

    parameters: list[ParameterInfo] = Field(default_factory=list)
    return_annotation: str | None = None
    is_async: bool = False
    rendered: str = "()"


class FunctionSymbol(BaseModel):
    """AST-extracted function or method symbol."""

    name: str
    qualname: str
    module: str
    file_path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    signature: SignatureInfo
    decorators: list[str] = Field(default_factory=list)
    docstring_summary: str = ""
    is_public: bool = True
    is_property: bool = False


class ClassSymbol(BaseModel):
    """AST-extracted class symbol with bases, decorators, and methods."""

    name: str
    qualname: str
    module: str
    file_path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    bases: list[str] = Field(default_factory=list)
    decorators: list[str] = Field(default_factory=list)
    docstring_summary: str = ""
    methods: list[FunctionSymbol] = Field(default_factory=list)
    class_attributes: list[str] = Field(default_factory=list)
    is_public: bool = True


class ImportEdge(BaseModel):
    """Module-level import relationship extracted from AST."""

    source_module: str
    target_module: str
    imported_names: list[str] = Field(default_factory=list)
    is_relative: bool = False
    is_type_checking_only: bool = False


class ReexportInfo(BaseModel):
    """Explicit symbol re-export (e.g. `from .core import Command as Command`)."""

    exported_name: str
    source_module: str
    source_symbol: str


class ModuleSummary(BaseModel):
    """Structured AST summary of one Python source module."""

    module_name: str
    file_path: str
    line_count: int = Field(ge=0)
    docstring_summary: str = ""
    all_exports: list[str] = Field(default_factory=list)
    reexports: list[ReexportInfo] = Field(default_factory=list)
    classes: list[ClassSymbol] = Field(default_factory=list)
    functions: list[FunctionSymbol] = Field(default_factory=list)
    imports: list[ImportEdge] = Field(default_factory=list)
    top_level_constants: list[str] = Field(default_factory=list)


class PublicApiEntry(BaseModel):
    """Discovered public API symbol exported by the repository."""

    public_name: str
    short_name: str
    kind: str  # class | function | constant | lazy_attr
    defined_in_module: str
    defined_in_file: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    signature: str | None = None
    docstring_summary: str = ""
    exported_via: str


class ComponentCluster(BaseModel):
    """Cohesive architectural component derived from dependency & AST analysis."""

    component_name: str
    modules: list[str] = Field(default_factory=list)
    role_summary: str = ""
    public_api_count: int = Field(default=0, ge=0)
    internal_dependencies: list[str] = Field(default_factory=list)
    external_dependents: list[str] = Field(default_factory=list)
    key_symbols: list[str] = Field(default_factory=list)


class DependencyGraph(BaseModel):
    """Directed internal module dependency graph and architectural components."""

    nodes: list[str] = Field(default_factory=list)
    edges: list[tuple[str, str]] = Field(default_factory=list)
    in_degree: dict[str, int] = Field(default_factory=dict)
    out_degree: dict[str, int] = Field(default_factory=dict)
    components: list[ComponentCluster] = Field(default_factory=list)


class TestCaseInfo(BaseModel):
    """Discovered test function/method in the upstream test suite."""

    node_id: str
    name: str
    file_path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    decorators: list[str] = Field(default_factory=list)
    imported_modules: list[str] = Field(default_factory=list)
    referenced_symbols: list[str] = Field(default_factory=list)


class TestMapping(BaseModel):
    """Inventory of upstream tests and bidirectional source-to-test relationships."""

    test_files: list[str] = Field(default_factory=list)
    total_test_functions: int = Field(default=0, ge=0)
    source_to_tests: dict[str, list[str]] = Field(default_factory=dict)
    symbol_to_tests: dict[str, list[str]] = Field(default_factory=dict)
    untested_public_symbols: list[str] = Field(default_factory=list)
    test_cases: list[TestCaseInfo] = Field(default_factory=list)


class DocSection(BaseModel):
    """Parsed documentation heading/section."""

    file_path: str
    title: str
    level: int = Field(ge=1)
    start_line: int = Field(ge=1)
    keywords: list[str] = Field(default_factory=list)
    summary: str = ""


class FeatureInventoryItem(BaseModel):
    """Existing documented or implemented feature entry used for novelty verification."""

    name: str
    category: str
    source_type: str  # code | doc | changelog
    evidence_path: str
    summary: str = ""
    keywords: list[str] = Field(default_factory=list)


class DocumentationInventory(BaseModel):
    """Documentation sections and existing-feature inventory."""

    doc_files: list[str] = Field(default_factory=list)
    sections: list[DocSection] = Field(default_factory=list)
    existing_features: list[FeatureInventoryItem] = Field(default_factory=list)


class ContextSnippet(BaseModel):
    """Minimal relevant source or doc slice returned by deterministic retrieval."""

    file_path: str
    symbol_name: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    score: float = Field(ge=0.0)
    reason: str
    content: str


class ContextBundle(BaseModel):
    """Token-bounded minimal context payload for downstream reasoning."""

    query: str
    token_budget_chars: int = Field(ge=1)
    total_chars: int = Field(ge=0)
    snippets: list[ContextSnippet] = Field(default_factory=list)
    related_tests: list[str] = Field(default_factory=list)


class NoveltyCheckResult(BaseModel):
    """Evidence-backed novelty evaluation against code, symbols, and documentation."""

    proposal_title: str
    status: NoveltyStatus
    is_novel: bool
    overlap_score: float = Field(ge=0.0, le=1.0)
    matched_symbols: list[str] = Field(default_factory=list)
    matched_docs: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


class FeatureOpportunity(BaseModel):
    """Grounded, non-hardcoded new-feature opportunity discovered from repository structure."""

    opportunity_id: str
    title: str
    target_component: str
    target_module: str
    target_symbols: list[str] = Field(default_factory=list)
    extension_kind: str
    rationale: str
    evidence_paths: list[str] = Field(default_factory=list)
    related_tests: list[str] = Field(default_factory=list)
    complexity_score: float = Field(ge=0.0, le=1.0)
    confidence_score: float = Field(ge=0.0, le=1.0)
    novelty: NoveltyCheckResult


class RepoKnowledgeGraph(BaseModel):
    """Complete commit-pinned repository intelligence artifact."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0"
    package_name: str
    snapshot: RepositorySnapshot
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    modules: list[ModuleSummary] = Field(default_factory=list)
    public_api: list[PublicApiEntry] = Field(default_factory=list)
    dependency_graph: DependencyGraph
    test_mapping: TestMapping
    documentation: DocumentationInventory
    opportunities: list[FeatureOpportunity] = Field(default_factory=list)
