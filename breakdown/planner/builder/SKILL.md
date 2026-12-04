---
name: builder
description: Intended deterministic, zero-LLM mutation operation; current repository implementation still uses a model-backed CodingBackend and is not compliant.
---
# Builder

## Intended Responsibility and Mutation Boundary

The intended Builder contract is deterministic, zero-LLM mutation of approved File Actions using staged `CodeFile` artifacts. Builder must not generate file contents, choose architecture, expand target paths, run arbitrary commands, use Git, or decide approval. The Application owns authorization, integrity checks, workflow state, and persistence.

The established Builder target identifiers are `run_builder()`, `apply_file_action()`, and `built_record`. They are not interchangeable with arbitrary model-generated file edits.

## Execution Names and Results

Use the user-designated operation names: `exec()` begins work on the continuing conversation/session; `exec_plan()` executes the accepted plan; `check_point()` captures a checkpoint; and `memory_store()` stores memory. Keep these operations separate from `SessionResult`, which is the execution output and telemetry record. A result is not the operation that begins work, and it is not a second workflow input.

This branch does not define callable functions with those exact names. The concrete implementation currently available is:

| Requested name | Current implementation evidence |
|---|---|
| `exec()` | No function by this name. `WorkflowEngine.start_run(request_text, user_identity=..., session_id=...)` creates a run; `WorkflowEngine.advance(run_id)` processes the next workflow operation. |
| `exec_plan()` | No function by this name. `Planner.create_implementation_plan(...)` creates the typed plan; it does not execute that plan. The current Builder path is model-backed and is not a compliant substitute. |
| `check_point()` | No function by this name. `capture_source_checkpoint(root)` captures repository identity and file hashes and returns `SourceCheckpoint`. |
| `memory_store()` | No function by this name. `MemoryStore.write(path, content, run_id=...)` appends an immutable memory revision. |

Use the requested names when referring to the intended API. Do not claim they are callable or that they ran until the corresponding functions are implemented and an actual result is returned.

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
