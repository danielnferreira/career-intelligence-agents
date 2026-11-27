# ADR 0001: private tenant data and durable workflow requests

Date: 2026-11-25. Status: proposed; independent Antigravity review pending.
Owner: Codex.

Use FastAPI/Strawberry, Firebase bearer identity, Firestore transactions and private GCS.
Derive personal tenant IDs from verified UID. Namespace staging/production. Do not accept tenant
IDs from the client. Document originals are content addressed and create-only in cloud storage.

Use a workflow document as transactional outbox rather than dispatching remote tasks inside a
Firestore transaction. This prevents task publication without committed state. Antigravity will
implement a dispatcher with leases, bounded attempts, durable checkpoints and dead-letter handling.

Consequences: cloud provisioning and a worker integration are required before workflows execute.
Default execution stays disabled. Team membership and commercial billing remain future work.
Domain JSON payloads are provisional and must become typed reviewed contracts before UI freeze.
