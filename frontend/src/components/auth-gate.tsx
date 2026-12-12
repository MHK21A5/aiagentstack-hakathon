import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { ApiError, clearAccessToken, getAccessToken, login, TRANSPORT_MODE } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

export function AuthGate({ children }: { children: ReactNode }) {
  const [hasToken, setHasToken] = useState(() => Boolean(getAccessToken()))
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const handleExpiredSession = () => setHasToken(false)
    window.addEventListener('agentshield:session-expired', handleExpiredSession)
    return () =>
      window.removeEventListener('agentshield:session-expired', handleExpiredSession)
  }, [])

  if (TRANSPORT_MODE !== 'real') return children

  const handleLogin = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      await login(username.trim(), password)
      setPassword('')
      setHasToken(true)
    } catch (reason) {
      setError(
        reason instanceof ApiError && reason.status === 401
          ? 'Username or password is incorrect.'
          : reason instanceof Error
            ? reason.message
            : 'Sign-in failed.'
      )
    } finally {
      setBusy(false)
    }
  }

  if (!hasToken) {
    return (
      <main className='flex min-h-svh items-center justify-center p-6'>
        <Card className='w-full max-w-md'>
          <CardHeader>
            <CardTitle>Sign in to AgentShield</CardTitle>
            <CardDescription>Use your AgentShield agent account to access contracts and approvals.</CardDescription>
          </CardHeader>
          <CardContent>
            <form className='space-y-4' onSubmit={handleLogin}>
              <div className='space-y-1.5'>
                <Label htmlFor='auth-username'>Username</Label>
                <Input id='auth-username' autoComplete='username' value={username}
                  onChange={(event) => setUsername(event.target.value)} required />
              </div>
              <div className='space-y-1.5'>
                <Label htmlFor='auth-password'>Password</Label>
                <Input id='auth-password' type='password' autoComplete='current-password'
                  value={password} onChange={(event) => setPassword(event.target.value)} required />
              </div>
              {error && <p role='alert' className='text-sm text-destructive'>{error}</p>}
              <Button className='w-full' type='submit' disabled={busy}>
                {busy ? 'Signing in…' : 'Sign in'}
              </Button>
            </form>
          </CardContent>
        </Card>
      </main>
    )
  }

  return (
    <>
      <div className='fixed right-4 top-3 z-50'>
        <Button variant='outline' size='sm' onClick={() => {
          clearAccessToken()
          setHasToken(false)
        }}>Sign out</Button>
      </div>
      {children}
    </>
  )
}
