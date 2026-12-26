"""junyir — make LLM calls cheaper while preserving quality.

Lower the cost of agent work at a fixed quality target:
  1. exact operations run as code (zero model calls)
  2. independent reasoning tasks share ONE request, bound to stable IDs
  3. compact evidence only when a preflight says it is safe
  4. every answer is validated; failures fall back individually
"""
from .backends import AnthropicBackend, CommandBackend, MockBackend, make_backend
from .batch import build_batch_prompt, build_single_prompt, parse_batch, parse_single
from .compact import normalize, preflight, verify
from .compile import Cascade, Gate, compile_log, load_compiled
from .exact import ContractError, Index
from .ledger import Ledger, regressions, score
from .router import Result, run_junyir, run_compact_individual, run_individual
from .types import Answer, CachedPrompt, Completion, Source, Task
from .extract import ExtractedRecord, ExtractionResult, Record, extract, grounded
from .schema import Schema
from .easy import ItemTask, Unresolved, amap, map, task  # noqa: A004 - junyir.map is the point
from .extract import in_range, matches, one_of, required

__version__ = "0.4.0"
__all__ = [
    "AnthropicBackend", "CommandBackend", "MockBackend", "make_backend",
    "build_batch_prompt", "build_single_prompt", "parse_batch", "parse_single",
    "normalize", "preflight", "verify", "ContractError", "Index",
    "Ledger", "regressions", "score", "Result", "run_junyir", "run_compact_individual", "run_individual",
    "Answer", "Completion", "Source", "Task",
    "Cascade", "Gate", "compile_log", "load_compiled",
    "CachedPrompt", "ExtractedRecord", "ExtractionResult", "Record", "Schema", "extract", "grounded",
    "ItemTask", "Unresolved", "amap", "map", "task", "in_range", "matches", "one_of", "required",
]
