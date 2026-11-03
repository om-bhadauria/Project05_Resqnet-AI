# RESQNET AI Coding Conventions

## Scope and planning

- Read the README and relevant docs before changing a component.
- Preserve user work: inspect Git status and nearby files before editing; do not overwrite/delete unrelated material.
- Treat docs/architecture.md, docs/security.md, and docs/api-contracts.md as the current baseline. Document changes to stated decisions or contracts.
- Keep work within the phase explicitly authorized by the task. Do not enable later-phase providers, production workflows, or integrations without explicit authorization.
- Prefer a modular monolith over services, queues, or infrastructure until an observed need justifies extraction.

## Repository boundaries

- Flutter: apps/citizen-mobile; React/Vite: apps/main-web and apps/rescue-dashboard.
- FastAPI transport belongs in backend/app/api; domain logic stays in its owner: incidents, risk_engine, satellite, rescue_coordination, or notifications.
- Keep versioned cross-client schemas and fixtures in shared/contracts; do not duplicate their meaning.
- Backend tests go in backend/tests; cross-application and contract tests in tests.
- Do not turn core into a domain catch-all.

## Code quality

- Use strict TypeScript, typed Python interfaces/models, and Dart analysis suited to the Flutter baseline.
- Favor small testable functions and dependency injection at integration boundaries.
- Validate at the API boundary. Generate IDs, timestamps, authorization scope, and audit context on the server.
- Use UTC and WGS84 [longitude, latitude].
- Update tests, contracts, and docs together when behavior changes.
- Add only minimal pinned dependencies for an authorized feature; local development must not require paid accounts.

## Safety-critical rules

- Keep predicted_risk, observed_incident, and verification_status separate in storage, APIs, labels, and UI.
- A citizen report starts unverified; submission is not confirmation.
- Never call an area guaranteed safe due to low risk or missing data. Surface source, freshness, and uncertainty.
- Do not fabricate live weather, satellite, AI, or provider data; label fixtures/demos/simulations.
- Simulations/test incidents retain their marker downstream. Server-side code blocks real SMS for them.
- No frontend secrets. Server/deployment secret storage only; never commit credentials.
- Require server authorization and audit logging for verification, rescue coordination, alert approval/delivery, and sensitive reads.

## Security and privacy

- Do not log credentials, tokens, raw private contacts, protected precise locations, or unrestricted evidence.
- Apply least privilege, organization scoping, validation, rate limiting, safe errors, and secure defaults.
- Treat future evidence uploads as untrusted: validate type/size, scan, control access, and use storage references.
- Do not enable providers, production recipients, or real notification delivery without explicit task authorization and operational approval.

## Verification and reporting

- Run the smallest relevant safe checks; do not install large dependency sets without authorization.
- Completion reports state changes, commands/results, risks or missing prerequisites, and the next authorized step.
- Never claim services are connected, alerts delivered, or models operational without environment/test evidence.
