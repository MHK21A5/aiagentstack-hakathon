# AgentShield Evidence Template

All slots below are **unmeasured until run**.

---

## Habib — Cluster & Security Evidence

| Check | Status | Artifact / Output Path | Notes |
| --- | --- | --- | --- |
| Cluster state before run | unmeasured until run | `TBD` | Pods, deployments, replica counts |
| Cluster state after run | unmeasured until run | `TBD` | Verify bounded changes only (`demo/web`, replicas 1–3) |
| Blocked call with zero adapter calls | unmeasured until run | `TBD` | Confirm `BLOCK` action never reached gateway/adapter |
| RBAC checks | unmeasured until run | `TBD` | ServiceAccount least-privilege verification |
| Reset commands & clean teardown | unmeasured until run | `TBD` | Exact commands used to restore baseline |

---

## B — Backend & Benchmark Evidence

| Metric / Check | Status | Raw Data Path | Notes |
| --- | --- | --- | --- |
| Policy evaluation latency (p50 / p95) | unmeasured until run | `TBD` | — |
| Approval 202 queue-to-execution latency | unmeasured until run | `TBD` | — |
| Contract revocation propagation time | unmeasured until run | `TBD` | — |
| Audit log completeness / throughput | unmeasured until run | `TBD` | — |
