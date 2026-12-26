# Changelog

All notable changes to this project. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-26

First release: Dispute Agent served as an AI platform service.

### Added
- Aegis guards on every boundary: customer messages, every tool result (with a stricter 0.25 threshold for data) and every reply; all model calls go through LLM Gateway (#2).
- HTTP service for customers and reviewers with human approval of credits and an audit endpoint; 34 scenarios run with and without the platform; export to EvalForge and its release gate in CI (#4).
- Results: customer personal data reaching the model 4 → 0, the only text removed from tool results was the poisoned memo (6/6), task success 62% → 68% with no regressions (#6).
- Project website (#8).

[Unreleased]: https://github.com/Enoch-Nemili/harborline-assist/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Enoch-Nemili/harborline-assist/releases/tag/v0.1.0
