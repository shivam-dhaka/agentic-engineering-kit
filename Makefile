PYTHON ?= python3
NODE ?= node

.PHONY: audit check lint test test-install test-release-audit test-review test-skills test-workflows

check: lint test audit

audit:
	$(PYTHON) scripts/release_audit.py .

lint:
	$(PYTHON) -m compileall -q scripts tests
	$(PYTHON) -c "import json, pathlib; [json.loads(pathlib.Path(path).read_text(encoding='utf-8')) for path in ('.claude-plugin/plugin.json', 'hooks/hooks.json')]"

test: test-install test-release-audit test-skills test-review test-workflows

test-install:
	$(PYTHON) -m unittest -v tests/install_test.py

test-release-audit:
	$(PYTHON) -m unittest -v tests/release_audit_test.py

test-skills:
	$(PYTHON) -m unittest -v tests/skills_test.py

test-review:
	$(NODE) --test tests/review_pipeline.test.mjs

test-workflows:
	$(PYTHON) -m unittest -v tests/workflow_state_test.py tests/worktree_guard_test.py tests/evidence_gate_test.py tests/workflow_contract_test.py
