# Product specification

Agentes de Vagas automates work before a manual job application. Initial audience is the owner;
architecture must evolve to multiple users and international operation.

Discover -> verify/deduplicate -> extract requirements -> evidence based match -> factual adaptation
-> ATS wording -> factual QA -> PDF -> human approval -> manual application tracking.
Never submit external applications or fabricate facts, links, salary, metrics or credentials.

Default search: Brazil, remote, estimated minimum fit 80%, priority roles defined in Preferences;
weekdays 09:00 America/Sao_Paulo. Schedule is stored but disabled until Scheduler integration.
LinkedIn is excluded. Hybrid Niteroi/RJ compatibility must be user configured.
Job state: active/closed/unknown. HTTP 200 alone cannot establish active status.
Application states: found, selected, resume_preparing, ready, sent_manually, interview, offer,
rejected, archived. Sending requires explicit manual confirmation.

PT/EN original resumes are immutable and four-page references. Generated versions preserve facts,
chronology and proven credentials; unknown requirements remain gaps/unknown. Human approval and
factual QA gate readiness. Public download filenames must preserve the owner's official names;
internal IDs and tenant scoped paths distinguish versions. User configurable safe names are pending.

Frontend modules, matching, source integrations, PDF generation, agent orchestration, market analysis,
cost monitoring and production deployment remain tracked deliverables, not simulated data.
