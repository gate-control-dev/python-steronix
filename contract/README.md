# Contract

`openapi.1.1.0.yaml` is the OpenAPI document of the Steronix integrations
API at tag `integrations-v1.1.0` of the `gate-control-dev/api` repository
(TypeSpec source `typespec/integrations/`). It is a copy and is never edited
here: a new contract version comes as a new file from a new tag.

`tests/test_contract.py` checks the library against it: the required fields
of every model, an error class for every problem code, the
`Idempotency-Key` pattern and the actor types.
