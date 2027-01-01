# Security policy

Version 0.1.0 is a local educational reference. It has no network listener, provider API, real voice or messaging integration, persistence, or user authentication. It must not process real customer/employee details, credentials, payment information, or regulated records. Use only fictional input.

## Boundary and limitations

- `Bridge.submit()` accepts strict allowlisted intents. The separate `Bridge.confirm()` path assumes the calling host already authenticated and authorized the human operator. Neither a random review ID nor a request ID authenticates a person.
- The CLI combines both paths solely for demonstration; it is not safe to expose the stdin protocol to an untrusted model able to submit confirmations. Treat everything submitted by a model as untrusted data, not authorization.
- Process-local replay protection and locks do not provide distributed exactly-once semantics. State is lost on restart. The demo does not implement durable storage, identity, tenant boundaries, review deadlines, transport/authentication, external provider safeguards or production-grade rate limiting. Its bounds only limit individual input and stored request count.
- The synthetic local note can contain arbitrary printable text within a length bound. No PII or secret detection is promised. Keep actual private information out of the demo.
- Never copy the reference into a live integration without independent security design and review. See README for production requirements.

## Reporting a vulnerability

Use the repository's private security-reporting facility if its maintainer enables one. If that is unavailable, contact the maintainer through a verified private channel; do not post credentials, private records, or actionable exploit details in a public issue. Include the minimal fictional reproduction, the version, expected behavior and observed behavior. Do not test against an unrelated real service or other person's account. No bug bounty or response-time guarantee is offered.
