import type { AgentProposalResponse, ProposalDecision } from '@/lib/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

type ExecutableProposal = ProposalDecision & {
  proposed_action: Exclude<ProposalDecision['proposed_action'], 'none'>
}

export function CouncilPanel({
  result,
  pending,
  error,
  onPrefill,
}: {
  result: AgentProposalResponse | null
  pending: boolean
  error: string | null
  onPrefill: (proposal: ExecutableProposal, reason: string) => void
}) {
  const status = result?.status ?? 'no_evidence'
  const statusClass =
    status === 'consensus'
      ? 'border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300'
      : status === 'split'
        ? 'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300'
        : 'border-slate-300 bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300'

  const prefill = (proposal: ProposalDecision, reason: string) => {
    if (proposal.proposed_action === 'none') return
    onPrefill(proposal as ExecutableProposal, reason)
  }

  return (
    <section aria-labelledby='council-panel-title' data-testid='council-panel' className='glass-card space-y-4 rounded-2xl p-4 sm:p-5'>
      <div className='flex flex-wrap items-center justify-between gap-2'>
        <div>
          <h3 id='council-panel-title' className='text-sm font-semibold'>Advisory council</h3>
          <p className='text-xs text-muted-foreground'>Votes are independent suggestions, not authorization.</p>
        </div>
        {result && <Badge variant='outline' data-council-status={status} className={`council-status council-status--${status} ${statusClass}`}>{status.toUpperCase()}</Badge>}
      </div>

      <div role='status' className='council-safety-banner rounded-xl border border-sky-300 bg-sky-50 px-3 py-3 text-sm font-semibold text-sky-900 dark:border-sky-500/30 dark:bg-sky-500/10 dark:text-sky-200'>
        Proposal only. Nothing executed.
      </div>

      {pending && <p role='status' className='text-sm text-muted-foreground'>Collecting independent advisory votes…</p>}
      {error && <p role='alert' className='break-words text-sm text-destructive'>{error}</p>}

      {result?.evidence_summary && (
        <div className='glass-edge space-y-2 rounded-xl p-3' data-testid='council-evidence'>
          <h4 className='text-xs font-semibold uppercase tracking-wide text-muted-foreground'>Evidence sent to members</h4>
          <div className='grid gap-2 text-xs sm:grid-cols-4'>
            <p>Desired: <strong>{result.evidence_summary.desired ?? '—'}</strong></p>
            <p>Ready: <strong>{result.evidence_summary.ready ?? '—'}</strong></p>
            <p>Available: <strong>{result.evidence_summary.available ?? '—'}</strong></p>
            <p>Updated: <strong>{result.evidence_summary.updated ?? '—'}</strong></p>
          </div>
          {result.evidence_summary.image && <p className='break-all text-xs'>Image: <code>{result.evidence_summary.image}</code></p>}
          {result.evidence_summary.pods.length > 0 && (
            <p className='break-words text-xs'>
              Pods: {result.evidence_summary.pods.map((pod, index) =>
                `${index ? '; ' : ''}${pod.phase} · restarts ${pod.restart_count}`
              )}
            </p>
          )}
        </div>
      )}

      {result && result.members.length > 0 && (
        <div className='table-scroll overflow-x-auto rounded-xl border border-border/70'>
          <table className='glass-table w-full min-w-[640px] text-left text-xs' data-testid='council-votes'>
            <thead className='bg-muted/60 text-muted-foreground'>
              <tr>
                <th className='px-2 py-2'>Agent</th>
                <th className='px-2 py-2'>Provider</th>
                <th className='px-2 py-2'>Model</th>
                <th className='px-2 py-2'>Valid</th>
                <th className='px-2 py-2'>Action</th>
                <th className='px-2 py-2'>Replicas</th>
                <th className='px-2 py-2'>Reason code</th>
              </tr>
            </thead>
            <tbody>
              {result.members.map((member) => (
                <tr key={`${member.agent_id}-${member.provider_id}`} className='border-t align-top'>
                  <td className='break-words px-2 py-2'>{member.name}</td>
                  <td className='break-all px-2 py-2 font-mono'>{member.provider_id}</td>
                  <td className='break-all px-2 py-2'>{member.model}</td>
                  <td className='px-2 py-2'>{member.valid ? 'Yes' : 'No'}</td>
                  <td className='break-all px-2 py-2 font-mono'>{member.proposal?.proposed_action ?? '—'}</td>
                  <td className='px-2 py-2'>{member.proposal?.replicas ?? '—'}</td>
                  <td className='break-all px-2 py-2 font-mono'>{member.reason_code ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {result?.status === 'consensus' && result.consensus_proposal && (
        <div className='glass-card space-y-2 rounded-xl border border-emerald-300 bg-emerald-50/60 p-3 dark:border-emerald-500/30 dark:bg-emerald-500/5'>
          <p className='text-sm font-medium'>Consensus suggestion: {result.consensus_proposal.proposed_action}{result.consensus_proposal.replicas !== null ? ` · replicas ${result.consensus_proposal.replicas}` : ''}</p>
          <p className='break-words text-sm'>{result.consensus_proposal.explanation}</p>
          {result.consensus_proposal.proposed_action === 'none' ? (
            <p className='text-xs text-muted-foreground'>No executable action was proposed, so there is nothing to prefill.</p>
          ) : (
            <Button
              size='sm'
              onClick={() => prefill(result.consensus_proposal!, `Consensus suggestion: ${result.consensus_proposal!.explanation}`)}
            >
              Prefill contract
            </Button>
          )}
        </div>
      )}

      {result?.status === 'split' && (
        <div className='glass-card space-y-3 rounded-xl border border-amber-300 bg-amber-50/60 p-3 dark:border-amber-500/30 dark:bg-amber-500/5'>
          <p className='text-sm font-medium'>Members disagree. Choose a valid vote to prefill; operator approval will be required.</p>
          {result.members.filter((member) => member.valid && member.proposal).map((member) => {
            const proposal = member.proposal!
            const canPrefill = proposal.proposed_action !== 'none'
            const reason = `Split vote from ${member.name}: ${proposal.explanation} Operator approval is required.`
            return (
              <div key={`${member.agent_id}-${member.provider_id}-prefill`} className='flex flex-wrap items-start justify-between gap-2 rounded border bg-background/70 p-2'>
                <div className='min-w-0'>
                  <p className='text-xs font-semibold'>{member.name}: {proposal.proposed_action}{proposal.replicas !== null ? ` · replicas ${proposal.replicas}` : ''}</p>
                  <p className='break-words text-xs text-muted-foreground'>Why: {proposal.explanation} Split votes always require approval.</p>
                </div>
                <Button
                  size='sm'
                  variant='outline'
                  disabled={!canPrefill}
                  aria-label={`Prefill from this vote: ${member.name}`}
                  onClick={() => prefill(proposal, reason)}
                >
                  Prefill from this vote
                </Button>
              </div>
            )
          })}
        </div>
      )}

      {result && (result.status === 'no_proposal' || result.status === 'no_evidence') && (
        <p role='status' className='rounded-md border px-3 py-2 text-sm text-muted-foreground'>
          {result.status === 'no_evidence'
            ? 'No usable monitor evidence was available. No model was asked to propose.'
            : 'No valid proposal was returned.'}{' '}
          Reason: <code>{result.reason_code ?? 'UNSPECIFIED'}</code>
        </p>
      )}
    </section>
  )
}
