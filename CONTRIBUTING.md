# Contributing to SHPA

Contributions, bug reports, and new fault-injection scenarios are welcome.

## Development setup

1. Fork the repository and create a feature branch:
   ```bash
   git checkout -b feat/my-change
   ```
2. Set up a Python 3.11+ virtual environment and install dependencies:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   pip install pytest ruff
   ```
3. Build the frontend console (Node 20+):
   ```bash
   cd frontend
   npm install
   npm run build
   ```

## Checks before opening a PR

Run the same checks enforced by GitHub Actions:

```bash
ruff check shpa tests
pytest -v
cd frontend && npx tsc --noEmit && npm run build
```

## Guidelines

- Never commit `.env` files, API keys, or local `data/warehouse.duckdb` / `data/shpa.db` state.
- Any new fault added to `shpa/pipeline/faults.py` should include corresponding detection/validation test cases in `tests/`.
- Keep `stg_trips` repair logic compatible with the AST whitelist in `shpa/agent/sandbox.py`.
