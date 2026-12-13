import { Button } from '@/components/ui/button'
import { AgentShieldLogo } from '@/components/brand-logo'

export function MaintenanceError() {
  return (
    <div className='error-page app-background h-svh'>
      <div className='m-auto flex h-full w-full flex-col items-center justify-center gap-2'>
        <AgentShieldLogo variant='mark' decorative className='brand-logo--error mb-3' />
        <h1 className='text-[7rem] leading-tight font-bold'>503</h1>
        <span className='font-medium'>Website is under maintenance!</span>
        <p className='text-center text-muted-foreground'>
          The site is not available at the moment. <br />
          We'll be back online shortly.
        </p>
        <div className='mt-6 flex gap-4'>
          <Button variant='outline'>Learn more</Button>
        </div>
      </div>
    </div>
  )
}
