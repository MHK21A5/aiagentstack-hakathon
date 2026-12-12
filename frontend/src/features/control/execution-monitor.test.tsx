import { describe, expect, it } from 'vitest'
import { render } from 'vitest-browser-react'

import type { ExecutionResponse } from '@/lib/api'
import { ExecutionMonitorDetails, RunStateBadge } from './index'

describe('Control execution monitor', () => {
  it('keeps the successful rollout visible and labels a blocked replay', async () => {
    const success: ExecutionResponse = {
      execution_id: 'execution-success',
      contract_id: 'contract-demo',
      status: 'SUCCEEDED',
      result: {
        reason_code: 'DISPATCHED',
        desired: 2,
        ready: 2,
        available: 2,
        updated: 2,
        rollout_complete: true,
      },
    }
    const replay: ExecutionResponse = {
      execution_id: 'execution-replay',
      contract_id: 'contract-demo',
      status: 'BLOCKED',
      error: {
        code: 'EXECUTION_LIMIT_EXCEEDED',
        message: 'Execution limit reached.',
      },
    }
    const { getByLabelText, getByText } = await render(
      <>
        <RunStateBadge state='SUCCEEDED' />
        <ExecutionMonitorDetails
          objective='Confirm the approved change'
          latestSuccessful={success}
          latestAttempt={replay}
        />
      </>
    )

    await expect
      .element(getByLabelText('Run state: SUCCEEDED'))
      .toBeInTheDocument()
    await expect
      .element(getByText('Replay blocked (original run succeeded)'))
      .toBeInTheDocument()
    await expect
      .element(getByText(/Rollout ready \/ desired: 2 \/ 2/))
      .toBeInTheDocument()
    await expect.element(getByText(/Gateway reason: DISPATCHED/)).toBeInTheDocument()
    await expect.element(getByText(/Updated: 2/)).toBeInTheDocument()
  })

  it('renders hostile objective and error strings as text, not markup', async () => {
    const objective = '<img src=x onerror=alert(1)>'
    const error = '<script>alert(1)</script>'
    const attempt: ExecutionResponse = {
      execution_id: 'execution-failed',
      contract_id: 'contract-demo',
      status: 'FAILED',
      error: { code: 'EXECUTION_FAILED', message: error },
    }
    const { getByTestId } = await render(
      <ExecutionMonitorDetails objective={objective} latestAttempt={attempt} />
    )

    await expect.element(getByTestId('objective-value')).toHaveTextContent(objective)
    await expect.element(getByTestId('execution-error')).toHaveTextContent(error)
  })

  it('shows gateway reason and partial rollout counts for an unknown attempt', async () => {
    const attempt: ExecutionResponse = {
      execution_id: 'execution-progressing',
      contract_id: 'contract-demo',
      status: 'UNKNOWN',
      result: {
        gateway_status: 'progressing',
        reason_code: 'DISPATCHED',
        desired: 3,
        ready: 2,
        available: 2,
        updated: 3,
        rollout_complete: false,
      },
      error: {
        code: 'EXECUTION_FAILED',
        message: 'Gateway rollout is still progressing.',
        details: { reason_code: 'DISPATCHED' },
      },
    }
    const { getByTestId } = await render(
      <ExecutionMonitorDetails objective='' latestAttempt={attempt} />
    )

    await expect.element(getByTestId('gateway-attempt-result')).toHaveTextContent(
      'Reason: DISPATCHED'
    )
    await expect.element(getByTestId('gateway-attempt-result')).toHaveTextContent(
      'Ready / desired: 2 / 3'
    )
    await expect.element(getByTestId('gateway-attempt-result')).toHaveTextContent(
      'Complete: false'
    )
  })
})
