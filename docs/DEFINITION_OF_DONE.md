# Definition of done

A feature needs functional code, current shared contracts, relevant executed tests, documentation,
authorization, error handling, observability, accepted criteria, traceable commit, integration evidence
and independent technical review. No known untreated critical vulnerability.

Local tests alone do not establish production readiness. Cloud features need real provider tests.
Resume generation needs factual, linguistic and visual four-page QA for PT/EN, persistence across
redeploy and two identically named versions without overwriting. Agent flows need cancellation,
bounded retries, provider failure, concurrency, quotas, kill switch and prompt-injection tests.

Production additionally needs cross-review, deploy approval, billing/credit/quota validation,
private storage/IAM checks, rollback/smoke evidence and E2E frontend integration.
