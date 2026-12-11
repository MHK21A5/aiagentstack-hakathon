# AgentShield UX & QA Checklist

## 1. Keyboard Access
- [ ] `Tab` / `Shift+Tab` navigates sidebar links (`/control`, `/contract`, `/approvals`, `/audit`), header controls (Search, Theme, Config), inputs, and action buttons in logical order.
- [ ] `Enter` / `Space` activates **STOP / Revoke**, **Start**, **Confirm**, **Approve once**, **Reject**, and **Refresh** buttons.
- [ ] `Escape` closes `AlertDialog` confirmations (STOP/Revoke, Reject) and returns focus to the trigger button.
- [ ] `CommandMenu` search shortcut opens and closes cleanly via keyboard.

## 2. Labels & Accessibility
- [ ] `<StatusBadge>` renders both an icon and text label (`aria-label="Status: <VALUE>"`) — never color alone.
- [ ] **Start run** objective input has an explicit `<Label htmlFor="run-objective">Objective</Label>`.
- [ ] `FixtureBanner` uses `role="status"` and `aria-live="polite"`.
- [ ] Disabled buttons (`Confirm`, `Start`, `Approve once`, `STOP / Revoke`) include visible helper text explaining why they are disabled.

## 3. Error, Empty, Loading, Stale, Expired, Revoked & UNKNOWN States
- [ ] **Loading**: Skeleton placeholders render on `/control`, `/contract`, `/approvals`, and `/audit` while initial queries load.
- [ ] **Empty**: Clean empty-state cards/rows render when contract, approvals, or audit entries are empty.
- [ ] **Error**: Destructive `<Alert>` with error message and **Retry** button renders on query failure.
- [ ] **Stale approval**: When `isStale && !isFetching` or `action.deadline <= now`, **Approve once** is disabled and the card explains why.
- [ ] **Expired contract**: When `contract.status === 'EXPIRED'` or `expiresAt <= now`, **Start**, **Confirm**, **STOP / Revoke**, and **Approve once** are disabled with an explanation banner.
- [ ] **Revoked contract**: When `contract.status === 'REVOKED'`, **Start**, **Confirm**, **STOP / Revoke**, and **Approve once** are disabled and the in-flight warning is shown.
- [ ] **UNKNOWN**: `UNKNOWN` status/state renders the `UNKNOWN` badge safely and disables **Approve once** / **Start**.
- [ ] **HTTP 202**: Approving an action shows `APPROVED` (queued / pending execution), never `SUCCEEDED` or a success toast.

## 4. Double-Click & Confirmation Guards
- [ ] Rapid double-click on **Approve once** sends at most one `POST /actions/{id}/approve` request (`inFlightRef` + `pendingIds` guard).
- [ ] **Confirm** on `/contract` becomes disabled immediately after click/confirmation.
- [ ] **Reject** on `/approvals` requires confirmation in `<AlertDialog>` before sending `POST /actions/{id}/reject`.
- [ ] **STOP / Revoke** on `/control` requires confirmation in `<AlertDialog>` stating in-flight work may still complete.

---

## Defect Log Template

| Defect ID | Action ID | Steps to Reproduce | Expected | Actual | Status |
| --- | --- | --- | --- | --- | --- |
| `DEF-001` | `act_...` | 1. ...<br>2. ... | ... | ... | Open |
