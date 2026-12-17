# Contratos compartidos. `contract.ts` regenera los tipos TS del WebClient: correrlo
# después de tocar cualquier tipo marcado con export_ts.
REPO_ROOT := $(abspath $(CURDIR)/../..)
WEBCLIENT := $(REPO_ROOT)/services/WebClient
SCHEMA := $(CURDIR)/build/contract.schema.json

.PHONY: test contract.schema contract.ts
.DEFAULT_GOAL := test

test:
	uv run pytest

contract.schema:
	mkdir -p $(CURDIR)/build
	uv run python -m contract.export > $(SCHEMA)

contract.ts: contract.schema
	mkdir -p $(WEBCLIENT)/src/contract
	$(WEBCLIENT)/node_modules/.bin/json2ts --unreachableDefinitions --additionalProperties false \
		--bannerComment "/* Generado desde packages/contract con 'make contract.ts'. NO EDITAR A MANO. */" \
		-i $(SCHEMA) -o $(WEBCLIENT)/src/contract/generated.ts
