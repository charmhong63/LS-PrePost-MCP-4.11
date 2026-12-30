# Third-party notices and provenance

## Windows 4.11 distribution

This repository is derived from **[lwz20210407/LS-PrePost-MCP](https://github.com/lwz20210407/LS-PrePost-MCP)** and licensed under the [MIT License](LICENSE).

- **Upstream source (`https://github.com/lwz20210407/LS-PrePost-MCP`)**: The Python runtime under `src/ls_prepost_mcp/` and `tools/synthetic_shell_result.py` are included from [lwz20210407/LS-PrePost-MCP at commit `913bb5e655dcaae3c833044e40c045a085d39a25`](https://github.com/lwz20210407/LS-PrePost-MCP/tree/913bb5e655dcaae3c833044e40c045a085d39a25) under the [MIT License](LICENSE) (`Copyright (c) 2026 LS-PrePost-MCP contributors`).
- **Local 4.11 additions**: `tools/serve_411.py`, `tools/stress_411.py`, `tools/fringe_411.py`, `tools/gui_411.py`, `tools/setup_411.py`, `tools/smoke_411.py`, `tools/demo_411.py`, `tests/test_profile411.py`, `tests/test_examples.py`, `Install-4.11.cmd`, `Start-GUI-4.11.cmd`, and the 4.11 README/documentation are original additions for Windows LS-PrePost 4.11, licensed under the [MIT License](LICENSE) (`Copyright (c) 2026 charmhong63`).

The upstream notices follow. No Ansys software, vendor binaries or customer models are included.

## Upstream notes

The original code in this repository is independently implemented. It is not a fork or wholesale copy of Malps-del/lspp-mcp-server. That project's architecture and static review findings informed the job isolation, artifact verification and source/capability separation used here.

## Redistributed command catalog

`src/ls_prepost_mcp/data/commands.tsv` is copied without intentional modification from [Hydrowelder/lsdyna-ls-prepost-cfile-support](https://github.com/Hydrowelder/lsdyna-ls-prepost-cfile-support/blob/main/valid_commands.tsv), retrieved 2026-09-30. Attribution: Hydrowelder and contributors. The upstream Apache License 2.0 is preserved in `third_party/cfile-support/LICENSE`.

This catalog is reference material. Upstream explicitly reports no command validation. Inclusion does not certify syntax, version support, effects, or compatibility with any installed LS-PrePost build.

## Referenced, not redistributed

- Ansys LS-PrePost User's Guide, tutorials and SCL/Python API documentation: source links and authored semantic/acceptance summaries only.
- Malps-del/lspp-mcp-server, Ansys-LSPP-AgentKit, K-agent and the other indexed repositories: attribution and findings, not copied server code.
- Local SCL/Python examples and research scripts: extracted capability descriptions, API names and failure cases; original files and models remain local.
- Projects with absent or custom licensing, including UMAT_2scale_LSDYNA, KooD3plotReader and several script collections, are reference-only until their reuse terms are resolved.

Optional `lasso-python` is installed under its own BSD-3-Clause license. Optional `ansys-dyna-core` (PyDYNA) is installed under MIT and powers the Deck/material adapter. LS-Reader is loaded only in a user-configured matching interpreter; its binary package is not redistributed. These dependency licenses do not grant rights to vendor software.
