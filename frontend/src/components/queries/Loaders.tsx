import { Skeleton } from '@/components/ui/skeleton'

interface Props {
  className?: string
}

export const TrackerLoader: React.FC<Props> = ({ className }) => (
  <div className={`flex w-full items-center gap-1 ${className || ''}`}>
    {new Array(8).fill(1).map((_, i) => (
      <Skeleton key={i} className="h-8 flex-1" />
    ))}
  </div>
)

export const ChartLoader: React.FC<Props> = ({ className }) => (
  <Skeleton className={`h-28 w-full ${className || ''}`} />
)

export const TextLoader: React.FC<Props> = ({ className }) => (
  <Skeleton className={className || 'h-4 w-16'} />
)

export const MetricLoader: React.FC<Props> = ({ className }) => (
  <Skeleton className={`h-8 w-24 ${className || ''}`} />
)

interface TableLoaderProps {
  columns?: number
  rows?: number
}

export const TableLoader: React.FC<TableLoaderProps> = ({ columns = 6, rows = 10 }) =>
  new Array(rows).fill(1).map((_, i) => (
    <tr key={i}>
      {new Array(columns).fill(1).map((_, j) => (
        <td key={j}>
          <Skeleton className="h-6 w-full" />
        </td>
      ))}
    </tr>
  ))
