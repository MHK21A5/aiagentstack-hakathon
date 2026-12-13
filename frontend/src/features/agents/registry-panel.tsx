import { useState } from 'react'
import { getAuthenticatedUser, TRANSPORT_MODE, useCreateProposerMutation, useProposerProvidersQuery, useProposersQuery, useSetProposerEnabledMutation } from '@/lib/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

export function AgentsRegistryPanel({ isAdmin: isAdminOverride }: { isAdmin?: boolean }) {
  const isAdmin = isAdminOverride ?? (
    TRANSPORT_MODE === 'real' && getAuthenticatedUser()?.role === 'ADMIN'
  )
  const providersQuery = useProposerProvidersQuery(isAdmin)
  const proposersQuery = useProposersQuery()
  const createMutation = useCreateProposerMutation()
  const toggleMutation = useSetProposerEnabledMutation()
  const [name, setName] = useState('')
  const [providerId, setProviderId] = useState('')
  const providers = providersQuery.data ?? []
  const selectedProvider = providers.find((provider) => provider.id === providerId)
  const errorMessage = (error: unknown) =>
    error instanceof Error ? error.message : 'Request failed.'

  const handleRegister = (event: React.FormEvent) => {
    event.preventDefault()
    if (!name.trim() || !selectedProvider) return
    createMutation.mutate(
      { name: name.trim(), provider_id: selectedProvider.id },
      { onSuccess: () => setName('') }
    )
  }

  return (
    <section aria-labelledby='agents-registry-title' data-testid='agents-registry'>
      <Card>
        <CardHeader>
          <CardTitle id='agents-registry-title'>Agents</CardTitle>
          <CardDescription>
            Configured proposers provide advisory votes only. They cannot execute actions.
          </CardDescription>
        </CardHeader>
        <CardContent className='space-y-5'>
          {isAdmin && (
            <form onSubmit={handleRegister} className='glass-edge space-y-3 rounded-xl p-4'>
              <div>
                <h3 className='text-sm font-semibold'>Register agent</h3>
                <p className='text-xs text-muted-foreground'>Choose a server-configured provider.</p>
              </div>
              <div className='grid gap-3 sm:grid-cols-[1fr_1.4fr_auto] sm:items-end'>
                <div className='space-y-1.5'>
                  <Label htmlFor='proposer-name'>Name</Label>
                  <Input
                    id='proposer-name'
                    value={name}
                    maxLength={64}
                    onChange={(event) => setName(event.target.value)}
                    autoComplete='off'
                    required
                  />
                </div>
                <div className='space-y-1.5'>
                  <Label htmlFor='proposer-provider'>Configured provider</Label>
                  <select
                    id='proposer-provider'
                    className='h-9 w-full rounded-md border border-input bg-background px-3 text-sm'
                    value={providerId}
                    onChange={(event) => setProviderId(event.target.value)}
                    disabled={providersQuery.isLoading || providers.length === 0}
                    required
                  >
                    <option value='' disabled>Select a configured provider</option>
                    {providers.map((provider) => (
                      <option key={provider.id} value={provider.id}>
                        {provider.id} · {provider.kind} · {provider.model} · key configured: {provider.key_configured ? 'yes' : 'no'}
                      </option>
                    ))}
                  </select>
                </div>
                <Button type='submit' disabled={!name.trim() || !selectedProvider || createMutation.isPending}>
                  {createMutation.isPending ? 'Registering…' : 'Register agent'}
                </Button>
              </div>
              {providers.length === 0 && !providersQuery.isLoading && (
                <p className='text-sm text-muted-foreground'>No providers are configured on the backend.</p>
              )}
              {providersQuery.isError && <p role='alert' className='text-sm text-destructive'>{errorMessage(providersQuery.error)}</p>}
              {createMutation.isError && <p role='alert' className='text-sm text-destructive'>{errorMessage(createMutation.error)}</p>}
            </form>
          )}

          {!isAdmin && (
            <p className='rounded-md border border-muted px-3 py-2 text-sm text-muted-foreground'>
              Registration and enablement controls are available to ADMIN users only.
            </p>
          )}

          {proposersQuery.isLoading ? (
            <p className='text-sm text-muted-foreground'>Loading proposer registry…</p>
          ) : proposersQuery.isError ? (
            <p role='alert' className='text-sm text-destructive'>{errorMessage(proposersQuery.error)}</p>
          ) : (proposersQuery.data ?? []).length === 0 ? (
            <p className='text-sm text-muted-foreground'>No registered proposers yet.</p>
          ) : (
            <ul className='space-y-2'>
              {proposersQuery.data?.map((proposer) => (
                <li key={proposer.agent_id} className='flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border/70 bg-background/50 p-3'>
                  <div className='min-w-0 space-y-1'>
                    <p className='break-words text-sm font-medium'>{proposer.name}</p>
                    <p className='break-all font-mono text-xs text-muted-foreground'>
                      {proposer.provider_id} · {proposer.provider_kind ?? 'provider unavailable'} · {proposer.model ?? 'model unavailable'}
                    </p>
                    <p className='text-xs text-muted-foreground'>Registered by {proposer.created_by}</p>
                  </div>
                  <div className='flex items-center gap-2'>
                    <Badge variant='outline' data-status={proposer.enabled ? 'ACTIVE' : 'UNKNOWN'} className='status-pill'>{proposer.enabled ? 'ENABLED' : 'DISABLED'}</Badge>
                    {isAdmin && (
                      <button
                        type='button'
                        role='switch'
                        aria-checked={proposer.enabled}
                        aria-label={`${proposer.enabled ? 'Disable' : 'Enable'} ${proposer.name}`}
                        disabled={toggleMutation.isPending}
                        onClick={() =>
                          toggleMutation.mutate({ agentId: proposer.agent_id, enabled: !proposer.enabled })
                        }
                        className={`relative inline-flex h-6 w-11 shrink-0 rounded-full border transition-colors disabled:opacity-50 ${proposer.enabled ? 'border-emerald-600 bg-emerald-600 dark:border-emerald-500 dark:bg-emerald-500' : 'border-slate-300 bg-slate-200 dark:border-slate-700 dark:bg-slate-800'}`}
                      >
                        <span
                          aria-hidden='true'
                          className={`pointer-events-none mt-0.5 size-4 rounded-full bg-white shadow transition-transform ${proposer.enabled ? 'translate-x-5' : 'translate-x-0.5'}`}
                        />
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
          {toggleMutation.isError && <p role='alert' className='text-sm text-destructive'>{errorMessage(toggleMutation.error)}</p>}
        </CardContent>
      </Card>
    </section>
  )
}
