import { describe, expect, it } from 'vitest'
import { render } from 'vitest-browser-react'
import { ApprovalNextStepNotice } from './index'

describe('approval next step', () => {
  it('clarifies that consent does not execute and links to Control', async () => {
    const { getByRole, getByText } = await render(<ApprovalNextStepNotice />)

    await expect
      .element(getByText(/Consent is recorded; it does not start execution/))
      .toBeInTheDocument()
    await expect
      .element(getByRole('link', { name: 'Go to Control' }))
      .toHaveAttribute('href', '/control')
  })
})
