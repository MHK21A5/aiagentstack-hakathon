# Wellknown listing draft — not submitted

**Status:** draft for team review only. No Wellknown API or `submit_agent` tool was called.

## What submission requires

The [Wellknown MCP guide](https://wellknown.network/docs/mcp) describes
`submit_agent` as accepting either a card URL or an inline manifest. The
[announcement guide](https://wellknown.network/docs/submit) demonstrates an
inline manifest with `name`, `kind`, and `summary`, and optional fields for
repository, homepage, protocols, endpoints, tags, pricing, and skills. A
submission creates an **unverified** record; advertised network endpoints are
queued for an initial check. Duplicate sources attach to an existing record,
and the response includes a claim URL. Anonymous submissions are limited to
five per hour; keyed submission requires the `submit` scope. The page does not
fully specify which inline-manifest fields are mandatory beyond the documented
examples.

## Draft inline manifest

No endpoint, repository, homepage, key, or internal hostname is supplied.
Those fields must not be guessed.

```json
{
  "name": "AgentShield Advisory Council",
  "kind": "agent",
  "summary": "An advisory council that reviews minimized deployment evidence and returns independent, bounded remediation proposals for human review. It cannot create or approve contracts and cannot execute actions.",
  "protocols": [],
  "tags": ["advisory", "human-review", "policy"],
  "skills": [
    {
      "name": "propose_bounded_remediation",
      "description": "Uses allowlisted deployment counts and pod-health summaries to return a validated scale, restart, or no-action proposal. A proposal does not grant authority."
    },
    {
      "name": "independent_council_votes",
      "description": "Aggregates independent valid votes into consensus, split, no_proposal, or no_evidence and flags cases for human review."
    }
  ]
}
```

The protected target is fixed by design in the implementation; the public
listing deliberately omits its namespace and deployment names.

## Questions before publication

1. Should this internal backend council be listed before it has a public,
   supported endpoint or Agent Card?
2. Is `kind: agent` correct, or should the team describe a future public MCP
   server/tool instead? Which protocol and capabilities are actually exposed?
3. Who owns the listing and will claim it? What public card, repository, or
   homepage may be added, if any?
4. Is the summary accurate about independent providers, evidence minimization,
   and the fact that no proposal can execute or approve an action?
5. What should be disclosed publicly about objectives and minimized evidence
   being sent to configured providers?
6. Are the tags and skill names acceptable, and should provider/model names be
   omitted from the public record?
7. Who will review the unverified record and its initial observed status before
   any listing is announced?
