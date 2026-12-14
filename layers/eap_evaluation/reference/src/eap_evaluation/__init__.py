"""Evaluation: an offline gate that replays fixed suites through a solution's pipeline.

Online sampling (`EvaluationLayer`) is designed, not built: see design.md.
"""

from eap_evaluation.cases import (
    SOURCES,
    Case,
    CaseSource,
    GuardrailsCases,
    PersonalDataCases,
    parse_marks,
)
from eap_evaluation.checks import (
    CHECKS,
    Check,
    GuardrailsCheck,
    HiddenCheck,
    Outcome,
    RestoredCheck,
    Result,
)
from eap_evaluation.config import EvaluationConfig, SuiteConfig, data_file, load_config
from eap_evaluation.layer import EvaluationLayer
from eap_evaluation.report import Compared, compare, failed, report
from eap_evaluation.runner import AUDIT_SUITE, Suite, SuiteRun, Target, TestModel, run, suites

__all__ = [
    "AUDIT_SUITE",
    "CHECKS",
    "SOURCES",
    "Case",
    "CaseSource",
    "Check",
    "Compared",
    "EvaluationConfig",
    "EvaluationLayer",
    "GuardrailsCases",
    "GuardrailsCheck",
    "HiddenCheck",
    "Outcome",
    "PersonalDataCases",
    "RestoredCheck",
    "Result",
    "Suite",
    "SuiteConfig",
    "SuiteRun",
    "Target",
    "TestModel",
    "compare",
    "data_file",
    "failed",
    "load_config",
    "parse_marks",
    "report",
    "run",
    "suites",
]
