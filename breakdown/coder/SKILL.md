---
name: coder
description: Intended CodeFile-producing operation; current repository implementation exposes read-only analyze_code and does not implement CodeFile storage.
---
# Coder

## Intended Responsibility

The target workflow contract expects Coder to produce one complete staged `CodeFile` artifact for one assigned task. Coder must not write to the target repository, change unassigned tests, choose architecture, add dependencies, or expand target paths.

## Operation Entry Point (Python; not a model tool)

`Coder.analyze_code(input_value: CodeAnalysisRequest, context: StageContext) -> CodeAnalysisEvidence`

The Application dispatches this method through `activate_role_contract()`. It calls the internal `generate_structured()` helper and returns `CodeAnalysisEvidence`. This is a read-only analysis operation, not the intended CodeFile-producing operation.

The live adapter uses OpenAI-compatible Chat Completions `tool_calls`. This branch does not implement Anthropic Messages `tool_use` blocks or Anthropic Tool Runner APIs. The model receives only registered entries from `TOOLS` included in Coder's role grant. Python Application methods and `generate_structured()` are not model-callable tools.

## Implementation Gap

The target CodeFile contract is not implemented. There is no `store_code_file()` function, CodeFile artifact writer, `static_parse()` function, or `verify_contract()` function in this branch. Do not claim that CodeFile content has been created, stored, statically parsed, contract-verified, or hashed. A CodeFile-producing task remains blocked until these concrete implementation paths and their schemas are present.

Do not substitute `analyze_code()` for CodeFile creation. It answers bounded read-only code questions and returns `CodeAnalysisEvidence`; it does not produce the file-content artifact expected by the target workflow.

## Model-callable Tools

The current Coder grant contains only these registered read-only tools:

| Tool | Purpose |
|---|---|
| `source_search` | Search text files inside the target repository |
| `source_read` | Read one UTF-8 text file inside the target repository |
| `memory_list` | List prior-run memory documents |
| `memory_read` | Read a prior-run memory document |
| `memory_search` | Search prior-run memory content |

These capabilities support bounded repository analysis and prior-run context. They do not store CodeFile content, verify a generated file against an import contract, or write to the target repository.

## Execution Rules

For a task that requires staged CodeFile output, report that the CodeFile production path is not implemented and leave the task blocked. Do not simulate `store_code_file()`, invent a file artifact reference, or produce a storage Receipt.

For an explicitly dispatched read-only analysis operation, answer only the supplied question and cite file evidence returned by actual registered tools. If the required source cannot be inspected, report the limitation instead of inferring its contents.

## Completion

The current `analyze_code()` operation may complete when its actual typed output is valid. That does not imply the target CodeFile task is complete. Never claim CodeFile creation, persistence, validation, or mutation without an implemented operation and an Application-verified result.
