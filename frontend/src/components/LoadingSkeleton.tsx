import React from 'react'

interface LoadingSkeletonProps {
  variant?: 'kpi' | 'row' | 'avatar' | 'none'
  className?: string
  size?: 'sm' | 'md' | 'lg'
}

function LoadingSkeleton({
  variant = 'kpi',
  className,
  size = 'md',
}: LoadingSkeletonProps) {
  const getShimmerStyle = () => {
    const durationMap: Record<'sm' | 'md' | 'lg', number> = { sm: 1.2, md: 1.5, lg: 1.8 }
    const frame = `@keyframes shimmer { 0% { background-position: -200% center; } 100% { background-position: 200% center; } }`
    return `${frame} animation: shimmer ${durationMap[size]}s infinite ease-in-out;`
  }

  const kpiLines = [
    { w: '80%' },
    { w: '50%' },
    { w: '100%' },
  ]

  const rowLines = [
    { w: '100%', h: '0.8rem' },
    { w: '80%', h: '0.6rem' },
    { w: '60%', h: '0.5rem' },
  ]

  const avatarLines = [
    { w: '30%', h: '30%' },
    { w: '40%', h: '20%' },
  ]

  const renderKPI = () => (
    <div className={`skeleton ${className} ${getShimmerStyle()}`}>
      {kpiLines.map((line, i) => (
        <div key={i} className="mb-2" style={{ width: line.w }} />
      ))}
    </div>
  )

  const renderRow = () => (
    <div className={`skeleton ${className} ${getShimmerStyle()}`}>
      {rowLines.map((line, i) => (
        <div key={i} className="mb-1.5" style={{ width: line.w, height: line.h }} />
      ))}
    </div>
  )

  const renderAvatar = () => (
    <div className={`skeleton ${className} ${getShimmerStyle()}`}>
      {avatarLines.map((line, i) => (
        <div key={i} className="mb-1" style={{ width: line.w, height: line.h }} />
      ))}
    </div>
  )

  switch (variant) {
    case 'row':
      return renderRow()
    case 'avatar':
      return renderAvatar()
    case 'none':
      return null
    default:
      return renderKPI()
  }
}

export default LoadingSkeleton
export { LoadingSkeleton }