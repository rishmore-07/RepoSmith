"""Logical generation, verification, and packaging agents."""

from reposmith.agents.analyst import RepositoryAnalyst
from reposmith.agents.architect import TaskArchitect
from reposmith.agents.contracts import (
    AnalystReport,
    ArchitectPoolOutput,
    ArchitectProposal,
    CodeEditOp,
    CriticDecision,
    DiagnosticReport,
    FailureCategory,
    MutationGapAnalysis,
    PackagedTaskResult,
    SolutionDraft,
    SolutionWorkOutput,
    SpecAuthorOutput,
    TestAuthorContext,
    TestDraft,
    TestRepairDraft,
    TestWorkOutput,
)
from reposmith.agents.critic import NoveltyCritic
from reposmith.agents.packaging_agent import PackagingAgent
from reposmith.agents.solution_engineer import SolutionEngineer
from reposmith.agents.specification import SpecificationAgent
from reposmith.agents.test_engineer import IndependentTestEngineer
from reposmith.agents.test_repair_agent import (
    AdversarialTestRepairAgent,
    analyze_mutation_gaps,
)
from reposmith.agents.verification_coordinator import VerificationCoordinator

__all__ = [
    "AdversarialTestRepairAgent",
    "AnalystReport",
    "ArchitectPoolOutput",
    "ArchitectProposal",
    "CodeEditOp",
    "CriticDecision",
    "DiagnosticReport",
    "FailureCategory",
    "IndependentTestEngineer",
    "MutationGapAnalysis",
    "NoveltyCritic",
    "PackagedTaskResult",
    "PackagingAgent",
    "RepositoryAnalyst",
    "SolutionEngineer",
    "SolutionWorkOutput",
    "SolutionDraft",
    "SpecAuthorOutput",
    "SpecificationAgent",
    "TaskArchitect",
    "TestAuthorContext",
    "TestDraft",
    "TestRepairDraft",
    "TestWorkOutput",
    "VerificationCoordinator",
    "analyze_mutation_gaps",
]
