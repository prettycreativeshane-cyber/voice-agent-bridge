# Contributing

Thanks for helping improve this small educational reference. Keep changes provider-independent, dependency-free and runnable with synthetic data only.

1. Describe the behavior and its boundary. Add a focused test that fails before the change.
2. Prefer the smallest clear implementation. Reject unknown actions/fields; do not add arbitrary function dispatch, file paths, shell commands or network requests to the tool surface.
3. Test from the repository root: `python3 -m unittest discover -s tests -v` and `python3 -m voice_agent_bridge --demo`.
4. Update the README and security limitations if behavior changes. Do not imply authentication, durability or production guarantees that are absent.
5. Never commit API keys, real account IDs, private prompts, real transcripts, customer/employee records, proprietary source, credentials or provider exports. Examples must use invented data.

The maintainers review all contributions before accepting changes. By contributing, you agree to release your contribution under the repository's MIT license.
