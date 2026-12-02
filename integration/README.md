# Quillan v4.2 integration candidate (phase 1)

This branch is an integration workspace, not a production release. Four supporting repositories are pinned as Git submodules so their licenses, upstream provenance and independent release histories remain intact. The parent v4.2 research tree is preserved. No checkpoint conversion, kernel activation, MCP server, hardware optimizer, daemon or credential-bearing session is automatically executed.

## Build and verify

From the repository root, with Python 3.10+, Git, and network access:

```sh
python integration/build.py init
python integration/build.py status
python -m unittest discover -s integration -p 'test_*.py' -v
```

After reviewing the pinned sources, run either optional build target:

```sh
python integration/build.py native
python integration/build.py dashboard
```

Native requires x86-64 **with AVX2/FMA**, a C++17 compiler, CMake/CTest (3.20+ recommended). It configures Debug and runs CTest to preserve assertions. The current upstream CMake does not compile the CUDA source. The dashboard requires Node 22+ and npm; npm ci installs dependencies and can execute package lifecycle scripts. Neither target certifies model quality. The native binary goes under .build/native. No weights are downloaded. Component pins are committed gitlinks, not floating main branches.

## Ownership and consolidation

| Component | Canonical responsibility | Integration policy |
| --- | --- | --- |
| v4.2 parent | Historical architecture, research and v4.2 model | Preserve; choose and repair a canonical model entry point |
| quillan.cpp | Native CPU runtime and QBIN tooling | Build and smoke test first; require model/tokenizer/tensor parity |
| muse-kernels | CUDA SM 6.1 research | Opt-in only after kernel ABI, numerical and device parity |
| mcp-devkit | MCP services, shared formulas, orchestration | One server entry point per service; deny privileged tools by default |
| validation-kit | Dashboard, formula and hardware validation | Canonical dashboard source; migrate newer backend selectively |

Inventory on 2026-12-01: parent 758 tracked files (166 redundant hash entries); MCP 158 (22 redundant); validation 56; native 20; kernels 52. MCP and validation share 33 exact file hashes. No exact shared file hashes between the parent and the supporting trees. Counts are hash inventory results, not a proof of semantic equivalence. Keep duplicate copies until callers and divergent variants are reviewed.

## Release blockers

- v4.2 model.py references missing layers modules; inference.py and serve.py import a quillan module not found at the expected location. Inference uses dummy input IDs; server and CLI can silently use random weights. A production entry point must fail closed on absent/untrusted checkpoints and use the matching tokenizer.
- v4.2 model.py uses 32 mini-MoEs and integer-divides them among 6 layers; confirm distribution and checkpoint shapes. Native and MCP sources reference newer 34-expert Ronin designs. Do not relabel or load checkpoints across versions without compatibility tests.
- Native tests are smoke tests, not comprehensive mathematical parity. The CPU build globally enables AVX2/FMA; portability and actual CPU capability checks are needed. CMake does not currently integrate CUDA.
- Muse reports useful kernel microbenchmarks but full-model dispatch showed no speed gain in its interleaved experiment. Disabling auxiliary computations changes outputs; keep disabled optimization out of the default path.
- Validation runner expects a separate ONI training tree (03 - Training & Model) and hardcoded Windows fallback. Port its dependencies before running against v4.2. Do not execute Windows elevation/autoboost scripts by default.
- MCP includes backups, duplicate entry points, saved sessions and memory/state files. Review secrets, filesystem/network access and subprocess tools; no service auto-launch or privileged tools. Keep recorded state out of distributions.
- Separate model, MCP and hardware environments; current root requirements are historical and not a lockfile. Validate upstream licensing, including the validation repo's absent root LICENSE, before redistribution. Submodule checkout does not grant redistribution rights.

## Acceptance sequence

1. Verify all four exact pins and run integration unit tests.
2. Build native CPU and run CTest on supported hardware; add reference tensor and tokenizer parity tests.
3. Repair v4.2 model packaging; prove a deterministic small CPU forward pass, then strict checkpoint load and tokenizer round trip.
4. Port the validation runner with an explicit model adapter; publish passing and failing receipts.
5. Run MCP protocol handshake/list-tools smoke tests in isolated environments; authorize each consequential tool explicitly.
6. Test CUDA v1/v2 with matched tensors, seeds, driver and hardware; compare outputs and interleaved end-to-end latency before enabling.
7. Produce dependency locks, SBOM, release artifacts and reproducible CI only after the gates pass.

The parent EVIDENCE_STATUS.md remains authoritative for claim boundaries. The supporting READMEs distinguish frontier-harness results from native checkpoints. This branch does not claim production readiness or independent reproduction.
