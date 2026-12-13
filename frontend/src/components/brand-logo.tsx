import { cn } from '@/lib/utils'

export type AgentShieldLogoVariant = 'mark' | 'horizontal' | 'lockup'

type AgentShieldLogoProps = {
  variant?: AgentShieldLogoVariant
  className?: string
  decorative?: boolean
}

/** Uses only crops copied from the approved, untouched AgentShield JPEG. */
export function AgentShieldLogo({
  variant = 'horizontal',
  className,
  decorative = false,
}: AgentShieldLogoProps) {
  const accessible = !decorative

  return (
    <span
      className={cn('brand-logo glass-tile', `brand-logo--${variant}`, className)}
      aria-hidden={decorative || undefined}
    >
      {variant === 'lockup' ? (
        <img
          src='/brand/lockup.png'
          alt={accessible ? 'AgentShield — AI proposes. AgentShield protects.' : ''}
          draggable={false}
        />
      ) : variant === 'mark' ? (
        <img
          src='/brand/mark.png'
          alt={accessible ? 'AgentShield shield mark' : ''}
          draggable={false}
        />
      ) : (
        <>
          <img
            className='brand-logo__mark'
            src='/brand/mark.png'
            alt=''
            draggable={false}
          />
          <img
            className='brand-logo__wordmark'
            src='/brand/wordmark.png'
            alt={accessible ? 'AgentShield' : ''}
            draggable={false}
          />
        </>
      )}
    </span>
  )
}
