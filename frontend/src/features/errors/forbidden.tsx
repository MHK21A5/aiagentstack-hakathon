import { useNavigate, useRouter } from '@tanstack/react-router'
import { AgentShieldLogo } from '@/components/brand-logo'
import { Button } from '@/components/ui/button'

export function ForbiddenError() {
  const navigate = useNavigate()
  const { history } = useRouter()
  return (
    <div className='error-page app-background h-svh'>
      <div className='m-auto flex h-full w-full flex-col items-center justify-center gap-2'>
        <AgentShieldLogo variant='mark' decorative className='brand-logo--error mb-3' />
        <h1 className='text-[7rem] leading-tight font-bold'>403</h1>
        <span className='font-medium'>Access Forbidden</span>
        <p className='text-center text-muted-foreground'>
          You don't have necessary permission <br />
          to view this resource.
        </p>
        <div className='mt-6 flex gap-4'>
          <Button variant='outline' onClick={() => history.go(-1)}>
            Go Back
          </Button>
          <Button onClick={() => navigate({ to: '/' })}>Back to Home</Button>
        </div>
      </div>
    </div>
  )
}
