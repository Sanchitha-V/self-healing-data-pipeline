# Security Policy


## Sandbox Isolation Model

Because SHPA executes LLM-generated Python transforms (`stg_trips`), candidate code passes two isolation layers before validation:

1. **AST Static Policy (`shpa/agent/sandbox.py`)**: Rejects any import outside `pandas`, `numpy`, `re`, `math`, `datetime`, `difflib`, `json`; blocks `eval`, `exec`, `open`, `os`, `sys`, `subprocess`, dunder attribute access, and file/network I/O calls.
2. **Isolated Subprocess (`python -I`)**: Executes candidate transforms in a separate Python interpreter with stripped builtins, an import-hook whitelist, and a hard wall-clock timeout.

> **Note**: In a multi-tenant production deployment, replace the `python -I` subprocess worker with an ephemeral container (e.g., Docker/Firecracker) for OS-level cgroup and network-namespace isolation.

## Reporting a Vulnerability

If you discover a sandbox bypass or security issue, please open a private security advisory on GitHub or email the maintainers rather than filing a public issue with exploit details.
