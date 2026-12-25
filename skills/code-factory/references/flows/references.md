# Find reference implementations

Start from the requested behavior and search call sites, tests and recent history. Compare candidate implementations by domain, ownership, access boundary, lifecycle, test coverage and [pattern status](patterns.md). Follow the implementation through a real consumer. Avoid using generated files as the source of a rule.

Return a small map of task, path and symbol, reusable decision, corresponding test and limits. Cite the strongest rejected example and explain why. If no fit exists, identify the first contract and a test to establish a new reference.
