---
name: builder
description: Intended deterministic, zero-LLM mutation operation; current repository implementation still uses a model-backed CodingBackend and is not compliant.
---
# Builder

## Intended Responsibility and Mutation Boundary

The intended Builder contract is deterministic, zero-LLM mutation of approved File Actions using staged `CodeFile` artifacts. Builder must not generate file contents, choose architecture, expand target paths, run arbitrary commands, use Git, or decide approval. The Application owns authorization, integrity checks, workflow state, and persistence.

The established Builder target identifiers are `run_builder()`, `apply_file_action()`, and `built_record`. They are not interchangeable with arbitrary model-generated file edits.

## Basic Operation Vocabulary

Use simple names first:

| Operation | Meaning |
|---|---|
| `create()` | Construct a new artifact or structured output. |
| `exec()` | Begin or execute work. |
| `plan()` | Define the work, its steps, dependencies, and expected results. It does not execute the plan. |
| `discovery()` | Inspect sources and identify existing files, capabilities, constraints, and gaps. |
| `read()` | Retrieve existing content or state without changing it. |
| `write()` | Persist or change content at an authorized destination. |

Do not conflate `create()` with `write()`, or `plan()` with `exec()`. A `SessionResult` is the output and telemetry from an execution; it is not the operation that begins work and is not a second workflow input.

## Current Implementation Mapping

These are the concrete names currently present in this branch. They are implementation details, not replacements for the basic vocabulary.

| Basic operation | Current implementation |
|---|---|
| `create()` | No generic `create()` function. Specific producers create typed artifacts, such as `Planner.create_implementation_plan(...)`. |
| `exec()` | No generic `exec()` function. `WorkflowEngine.start_run(...)` creates the run; `WorkflowEngine.advance(run_id)` processes the next workflow operation. |
| `plan()` | `Planner.create_implementation_plan(...)` returns the typed plan; it does not execute it. |
| `discovery()` | No separate `discovery()` entrypoint exists in this branch's target package tree. |
| `read()` | The registered `source_read` / `memory_read` capabilities and `MemoryStore.read(...)` provide read operations within their defined scopes. |
| `write()` | `MemoryStore.write(...)` appends an immutable memory revision. This is Application-side storage, not a Builder model tool. |

Checkpoint capture is a specific operation implemented by `capture_source_checkpoint(root)`; it is not a reason to introduce a compound `check_point()` name into the basic vocabulary. No generic plan-execution function is currently implemented. The model-backed Builder path is not a compliant substitute. Do not claim an operation ran until its actual implementation returns a result.

## Application Capability and Proof Boundary

This document does not register tools or authorize execution. Builder receives no model-callable tool grant. Application functions are invoked by Application code, not by the model.

The live adapter uses OpenAI-compatible Chat Completions `tool_calls`; Anthropic Messages `tool_use` blocks and Anthropic Tool Runner are not implemented in this repository.

## Current Repository Implementation — Not Compliant

The current Python entrypoint is:

`Builder.execute_build(input_value: BuildExecutionInput, context: StageContext) -> BuildExecutionOutput`

It calls `_execute_task()`, which invokes `CodingBackend.apply_task()`. The configured live coding backend asks a model to generate file contents and writes them into the sandbox. Therefore, this branch's Builder path is model-backed and does not satisfy the zero-LLM mutation contract.

The repository does not implement `run_builder()`, `apply_file_action()`, or the required `built_record` persistence path. Do not claim those functions ran or that their outputs exist. This mismatch is a blocker, not a naming alias that can be corrected by renaming `execute_build()`.

## Model-callable Tools

None. Builder receives no `RoleToolkit` and its `ROLE_TOOL_ALLOWLIST` is empty. It has no model-callable `tool_calls` capability.

The names `path_allowed`, `read_target_file_state`, `validate_mutation_results`, `sha256`, and `validate_schema` are not registered model tools or implemented Application functions in this branch. `apply_file_action()` remains a target Application operation, but it is not implemented here.

## Required Execution Behavior

Until the deterministic implementation exists, do not report a Builder mutation as compliant with the target contract. Do not treat `CodingBackend.apply_task()` as an equivalent substitute for `apply_file_action()`, do not describe generated content as a staged CodeFile, and do not fabricate before/after receipts or a `built_record`.

The implemented preflight path uses `WorkflowEngine._freeze_and_preflight()`, `freeze_plan()`, and `run_preflight()`. The `verify_all` identifier appears as an Application methodology in `breakdown.yaml`; this branch does not expose a Python `verify_all()` function. Confirmation-ID generation, combined-seal computation, and preconfirmation-seal storage are not implemented as separate callable functions.

## Completion

The current `execute_build()` / `CodingBackend.apply_task()` path is implemented but violates the intended deterministic, zero-LLM Builder contract. It must not be reported as an approved `apply_file_action()` mutation or as producing a `built_record` until the target Application path is implemented and verified.
