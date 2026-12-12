import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import {
  AlertTriangle,
  Eye,
  EyeOff,
  Lock,
  LogIn,
  Shield,
  User,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  ApiError,
  getAccessToken,
  login,
  TRANSPORT_MODE,
} from '@/lib/api'
import { Button } from '@/components/ui/button'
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
        className='relative flex min-h-dvh flex-col justify-between overflow-hidden bg-[#F8FAFC] text-slate-900 dark:bg-[#070B14] dark:text-slate-100'
        style={{
          backgroundImage:
            'linear-gradient(to right, rgba(148, 163, 184, 0.14) 1px, transparent 1px), linear-gradient(to bottom, rgba(148, 163, 184, 0.14) 1px, transparent 1px)',
          backgroundSize: '36px 36px',
        }}
      >
        {/* Ambient radial emerald glow in dark mode */}
        <div
          className='pointer-events-none absolute inset-0 hidden bg-[radial-gradient(circle_at_78%_22%,rgba(16,185,129,0.16),transparent_48%)] dark:block'
          aria-hidden='true'
        />

        <header className='relative z-10 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white/85 px-6 py-2.5 backdrop-blur-md dark:border-slate-800/80 dark:bg-[#070B14]/85'>
          <div className='flex items-center gap-2.5'>
            <div className='flex size-7 items-center justify-center rounded-md border border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-400'>
              <Shield className='size-4' aria-hidden='true' />
            </div>
            <span className='text-sm font-bold tracking-tight'>
              AgentShield
            </span>
            <span className='rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 font-mono text-[11px] text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-400'>
              v1.2
            </span>
            <span className='rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-[11px] text-slate-700 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-300'>
              Operator Portal
            </span>
          </div>

          <div className='flex flex-wrap items-center gap-2 text-xs'>
            <span className='inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-slate-100 px-2.5 py-1 text-slate-600 dark:border-slate-700 dark:bg-slate-900/90 dark:text-slate-400'>
              <span>Gateway:</span>
              <span className='font-medium text-emerald-700 dark:text-emerald-400'>
                Connected
              </span>
            </span>
            <span className='hidden rounded-md border border-slate-200 bg-slate-100 px-2.5 py-1 text-slate-700 dark:border-slate-700 dark:bg-slate-900/90 dark:text-slate-300 sm:inline-flex'>
              Minikube Cluster
            </span>
            <span className='hidden rounded-md border border-slate-200 bg-slate-100 px-2.5 py-1 text-slate-700 dark:border-slate-700 dark:bg-slate-900/90 dark:text-slate-300 md:inline-flex'>
              Security Level: Human-in-Command
            </span>
            <button
              type='button'
              aria-label='Session security lock status'
              className='inline-flex size-7 items-center justify-center rounded-md border border-slate-200 bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-900/90 dark:text-slate-300'
            >
              <Lock className='size-3.5' aria-hidden='true' />
            </button>
          </div>
        </header>

        <main className='relative z-10 flex flex-1 flex-col items-center justify-center px-6 py-4'>
          <div className='w-full max-w-[460px] rounded-2xl border border-emerald-500/35 bg-white/95 p-6 shadow-[0_8px_30px_rgba(15,23,42,0.08)] backdrop-blur-xl sm:p-7 dark:border-emerald-400/45 dark:bg-[#0B111E]/95 dark:shadow-[0_0_55px_-12px_rgba(16,185,129,0.32)]'>
            {/* Centered 3D Metallic Emerald/Cyan Shield Icon */}
            <svg
              width='56'
              height='64'
              viewBox='0 0 56 64'
              fill='none'
              xmlns='http://www.w3.org/2000/svg'
              className='mx-auto mb-3 drop-shadow-[0_0_22px_rgba(16,185,129,0.45)]'
              aria-hidden='true'
            >
              <defs>
                <linearGradient
                  id='agentshield-emblem-outer'
                  x1='6'
                  y1='4'
                  x2='50'
                  y2='60'
                  gradientUnits='userSpaceOnUse'
                >
                  <stop offset='0%' stopColor='#34D399' />
                  <stop offset='50%' stopColor='#10B981' />
                  <stop offset='100%' stopColor='#06B6D4' />
                </linearGradient>
                <linearGradient
                  id='agentshield-emblem-inner'
                  x1='14'
                  y1='12'
                  x2='42'
                  y2='52'
                  gradientUnits='userSpaceOnUse'
                >
                  <stop offset='0%' stopColor='#6EE7B7' stopOpacity='0.9' />
                  <stop offset='55%' stopColor='#10B981' stopOpacity='0.75' />
                  <stop offset='100%' stopColor='#0891B2' stopOpacity='0.85' />
                </linearGradient>
              </defs>
              <path
                d='M28 3L51 11.5V29.5C51 44.2 41.2 56.1 28 61C14.8 56.1 5 44.2 5 29.5V11.5L28 3Z'
                fill='url(#agentshield-emblem-outer)'
                fillOpacity='0.22'
                stroke='url(#agentshield-emblem-outer)'
                strokeWidth='2.2'
                strokeLinejoin='round'
              />
              <path
                d='M28 9.5L45 16V29.2C45 40.6 37.6 49.9 28 54.1C18.4 49.9 11 40.6 11 29.2V16L28 9.5Z'
                fill='url(#agentshield-emblem-inner)'
                stroke='#A7F3D0'
                strokeOpacity='0.55'
                strokeWidth='1.4'
                strokeLinejoin='round'
              />
              <path
                d='M28 9.5V54.1C18.4 49.9 11 40.6 11 29.2V16L28 9.5Z'
                fill='#FFFFFF'
                fillOpacity='0.14'
              />
            </svg>

            <div className='mb-4 space-y-1 text-center'>
              <h1 className='text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-50'>
                Sign in to AgentShield
              </h1>
              <p className='text-xs text-slate-600 dark:text-slate-400'>
                Human-in-Command Operator Portal • Isolated from Agent &amp;
                Gateway Identities
              </p>
            </div>

            <form className='space-y-3.5' onSubmit={handleLogin}>
              <div className='space-y-1.5'>
                <Label
                  htmlFor='auth-username'
                  className='text-xs text-slate-700 dark:text-slate-300'
                >
                  Username / Operator ID
                </Label>
                <div className='relative rounded-md border border-slate-200 bg-slate-100/90 transition focus-within:border-emerald-500 focus-within:ring-2 focus-within:ring-emerald-500/25 dark:border-[#1E293B] dark:bg-[#070B14]/90 dark:focus-within:border-emerald-400 dark:focus-within:ring-emerald-500/25'>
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
                    className='border-0 bg-transparent pl-9 font-mono text-sm text-slate-900 shadow-none placeholder:text-slate-500 focus-visible:ring-0 dark:text-slate-100'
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
                <div className='relative rounded-md border border-slate-200 bg-slate-100/90 transition focus-within:border-emerald-500 focus-within:ring-2 focus-within:ring-emerald-500/25 dark:border-[#1E293B] dark:bg-[#070B14]/90 dark:focus-within:border-emerald-400 dark:focus-within:ring-emerald-500/25'>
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
                    className='border-0 bg-transparent pr-9 pl-9 font-mono text-sm text-slate-900 shadow-none placeholder:text-slate-500 focus-visible:ring-0 dark:text-slate-100'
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

              <div className='flex items-center justify-between text-xs'>
                <label
                  htmlFor='remember-device-12h'
                  className='flex cursor-pointer items-center gap-2 text-slate-600 dark:text-slate-400'
                >
                  <Checkbox
                    id='remember-device-12h'
                    checked={rememberDevice}
                    onCheckedChange={(v) => setRememberDevice(Boolean(v))}
                  />
                  <span>Remember device for 12h</span>
                </label>

                <button
                  type='button'
                  onClick={() =>
                    toast.info(
                      'Contact security administrator to rotate operator credentials'
                    )
                  }
                  className='text-cyan-600 hover:underline dark:text-cyan-400'
                >
                  Forgot password?
                </button>
              </div>

              {error && (
                <p
                  role='alert'
                  className='rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-500/40 dark:bg-rose-500/10 dark:text-rose-300'
                >
                  {error}
                </p>
              )}

              <Button
                className='h-10 w-full gap-2 bg-gradient-to-r from-emerald-500 to-teal-500 font-semibold text-slate-950 shadow-[0_0_24px_rgba(16,185,129,0.35)] hover:from-emerald-400 hover:to-teal-400'
                type='submit'
                disabled={busy}
              >
                <span>{busy ? 'Signing in…' : 'Sign in as Operator'}</span>
                <LogIn className='size-4' aria-hidden='true' />
              </Button>
            </form>

            <div className='mt-4 flex items-start gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-[11px] leading-relaxed text-amber-800 dark:border-amber-500/25 dark:bg-amber-500/5 dark:text-slate-400'>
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
          </div>

          <div className='mt-3.5 inline-flex items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50 px-4 py-1.5 text-xs font-medium text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-400'>
            <span className='size-2 rounded-full bg-emerald-500 dark:bg-emerald-400' />
            <span>
              Gateway RBAC Isolated • Zero Browser Cluster Credentials
            </span>
          </div>
        </main>

        <footer className='relative z-10 border-t border-slate-200 px-6 py-2.5 text-center text-[11px] text-slate-600 dark:border-slate-800/80 dark:text-slate-500'>
          AgentShield Security Gateway v1.2 • Strictly Human-in-Command • © 2026
          AgentShield Inc. • All sessions cryptographically audited
        </footer>
      </div>
    )
  }

  return <>{children}</>
}
