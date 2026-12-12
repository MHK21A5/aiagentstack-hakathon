import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import {
  AlertTriangle,
  Eye,
  EyeOff,
  Lock,
  Shield,
  User,
} from 'lucide-react'
import {
  ApiError,
  getAccessToken,
  login,
  TRANSPORT_MODE,
} from '@/lib/api'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

export function AuthGate({ children }: { children: ReactNode }) {
  const [hasToken, setHasToken] = useState(() => Boolean(getAccessToken()))
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [rememberDevice, setRememberDevice] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const handleExpiredSession = () => setHasToken(false)
    window.addEventListener('agentshield:session-expired', handleExpiredSession)
    return () =>
      window.removeEventListener(
        'agentshield:session-expired',
        handleExpiredSession
      )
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
      <div
        className='relative flex min-h-svh flex-col justify-between bg-[#F8FAFC] text-slate-900 dark:bg-[#070B14] dark:text-slate-100'
        style={{
          backgroundImage:
            'radial-gradient(circle at 50% 35%, rgba(16, 185, 129, 0.10), transparent 55%), linear-gradient(to right, rgba(148, 163, 184, 0.16) 1px, transparent 1px), linear-gradient(to bottom, rgba(148, 163, 184, 0.16) 1px, transparent 1px)',
          backgroundSize: '100% 100%, 36px 36px, 36px 36px',
        }}
      >
        <header className='flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white/85 px-6 py-3 backdrop-blur-md dark:border-slate-800/80 dark:bg-[#070B14]/85'>
          <div className='flex items-center gap-2.5'>
            <div className='flex size-7 items-center justify-center rounded-md border border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-400'>
              <Shield className='size-4' aria-hidden='true' />
            </div>
            <span className='text-sm font-semibold tracking-tight'>
              AgentShield
            </span>
            <span className='rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 font-mono text-[11px] text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-400'>
              v1.2
            </span>
            <span className='rounded border border-slate-200 bg-slate-100 px-2 py-0.5 text-[11px] text-slate-700 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-300'>
              Operator Portal
            </span>
          </div>
          <div className='flex flex-wrap items-center gap-2 text-xs'>
            <span className='inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-400'>
              <span className='size-1.5 rounded-full bg-emerald-500 dark:bg-emerald-400' />
              Gateway: Connected
            </span>
            <span className='hidden rounded-full border border-slate-200 bg-slate-100 px-2.5 py-1 text-slate-700 dark:border-slate-700 dark:bg-slate-900/90 dark:text-slate-300 sm:inline-flex'>
              Minikube Cluster
            </span>
            <span className='hidden rounded-full border border-slate-200 bg-slate-100 px-2.5 py-1 text-slate-700 dark:border-slate-700 dark:bg-slate-900/90 dark:text-slate-300 md:inline-flex'>
              Security Level: Human-in-Command
            </span>
            <span className='inline-flex size-7 items-center justify-center rounded-full border border-slate-200 bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-900/90 dark:text-slate-300'>
              <Lock className='size-3.5' aria-hidden='true' />
            </span>
          </div>
        </header>

        <main className='flex flex-1 flex-col items-center justify-center p-6'>
          <Card className='w-full max-w-md border-slate-200/90 bg-white/95 shadow-[0_8px_30px_rgba(15,23,42,0.08)] backdrop-blur-xl dark:border-emerald-500/25 dark:bg-[#0D1322]/90 dark:shadow-[0_0_55px_-15px_rgba(16,185,129,0.32)] dark:ring-1 dark:ring-cyan-500/15'>
            <CardHeader className='items-center text-center'>
              <div className='space-y-1'>
                <CardTitle className='text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50'>
                  Sign in to AgentShield
                </CardTitle>
                <CardDescription className='text-xs text-slate-600 dark:text-slate-400'>
                  Human-in-Command Operator Portal • Isolated from Agent &amp;
                  Gateway Identities
                </CardDescription>
              </div>
            </CardHeader>

            <CardContent className='space-y-4'>
              <form className='space-y-4' onSubmit={handleLogin}>
                <div className='space-y-1.5'>
                  <Label
                    htmlFor='auth-username'
                    className='text-xs text-slate-700 dark:text-slate-300'
                  >
                    Username / Operator ID
                  </Label>
                  <div className='relative'>
                    <User
                      className='pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-500 dark:text-slate-400'
                      aria-hidden='true'
                    />
                    <Input
                      id='auth-username'
                      autoComplete='username'
                      value={username}
                      onChange={(event) => setUsername(event.target.value)}
                      placeholder='operator@agentshield.internal'
                      className='border-slate-200 bg-slate-100/90 pl-9 font-mono text-sm text-slate-900 placeholder:text-slate-500 focus-visible:border-emerald-600 focus-visible:ring-sky-500/30 dark:border-[#1E293B] dark:bg-[#070B14]/80 dark:text-slate-100 dark:focus-visible:border-emerald-500/60 dark:focus-visible:ring-cyan-500/40'
                      required
                    />
                  </div>
                </div>

                <div className='space-y-1.5'>
                  <Label
                    htmlFor='auth-password'
                    className='text-xs text-slate-700 dark:text-slate-300'
                  >
                    Password
                  </Label>
                  <div className='relative'>
                    <Lock
                      className='pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-500 dark:text-slate-400'
                      aria-hidden='true'
                    />
                    <Input
                      id='auth-password'
                      type={showPassword ? 'text' : 'password'}
                      autoComplete='current-password'
                      value={password}
                      onChange={(event) => setPassword(event.target.value)}
                      placeholder='••••••••••••'
                      className='border-slate-200 bg-slate-100/90 pr-9 pl-9 font-mono text-sm text-slate-900 placeholder:text-slate-500 focus-visible:border-emerald-600 focus-visible:ring-sky-500/30 dark:border-[#1E293B] dark:bg-[#070B14]/80 dark:text-slate-100 dark:focus-visible:border-emerald-500/60 dark:focus-visible:ring-cyan-500/40'
                      required
                    />
                    <button
                      type='button'
                      onClick={() => setShowPassword((prev) => !prev)}
                      aria-label={
                        showPassword ? 'Hide password' : 'Show password'
                      }
                      className='absolute top-1/2 right-2.5 -translate-y-1/2 text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200'
                    >
                      {showPassword ? (
                        <EyeOff className='size-4' aria-hidden='true' />
                      ) : (
                        <Eye className='size-4' aria-hidden='true' />
                      )}
                    </button>
                  </div>
                </div>

                <label
                  htmlFor='remember-device-12h'
                  className='flex cursor-pointer items-center gap-2 text-xs text-slate-600 dark:text-slate-400'
                >
                  <Checkbox
                    id='remember-device-12h'
                    checked={rememberDevice}
                    onCheckedChange={(v) => setRememberDevice(Boolean(v))}
                  />
                  <span>Remember device for 12h</span>
                </label>

                {error && (
                  <p
                    role='alert'
                    className='rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-500/40 dark:bg-rose-500/10 dark:text-rose-300'
                  >
                    {error}
                  </p>
                )}

                <Button
                  className='w-full bg-emerald-600 font-semibold text-white shadow-sm hover:bg-emerald-700 dark:bg-emerald-500 dark:text-slate-950 dark:shadow-[0_0_24px_-6px_rgba(16,185,129,0.7)] dark:hover:bg-emerald-400'
                  type='submit'
                  disabled={busy}
                >
                  {busy ? 'Signing in…' : 'Sign in as Operator'}
                </Button>
              </form>

              <div className='flex items-start gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-[11px] leading-relaxed text-amber-800 dark:border-amber-500/25 dark:bg-amber-500/5 dark:text-slate-400'>
                <AlertTriangle
                  className='mt-0.5 size-3.5 shrink-0 text-amber-700 dark:text-amber-400'
                  aria-hidden='true'
                />
                <span>
                  Notice: Human authorization required. Service accounts and
                  autonomous agents are strictly blocked from operator
                  authentication.
                </span>
              </div>
            </CardContent>
          </Card>

          <div className='mt-5 inline-flex items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50 px-3.5 py-1.5 text-xs font-medium text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-400'>
            <span className='size-2 rounded-full bg-emerald-500 dark:bg-emerald-400' />
            <span>
              Gateway RBAC Isolated • Zero Browser Cluster Credentials
            </span>
          </div>
        </main>

        <footer className='border-t border-slate-200 px-6 py-3 text-center text-[11px] text-slate-600 dark:border-slate-800/80 dark:text-slate-500'>
          AgentShield Security Gateway v1.2 • Strictly Human-in-Command
        </footer>
      </div>
    )
  }

  return <>{children}</>
}
