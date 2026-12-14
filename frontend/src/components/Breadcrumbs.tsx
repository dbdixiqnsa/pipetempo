import { Link } from 'react-router'
import React from 'react'

interface Props {
  pipeline: { id: string; name: string }
  trigger?: { id: string; name: string }
  run?: { id: number }
  className?: string
}

const Separator = () => <span aria-hidden="true" className="text-muted-foreground/50">/</span>

const Breadcrumbs: React.FC<Props> = ({
  pipeline,
  trigger,
  run,
  className,
}) => {
  if (run && !trigger) {
    throw new Error('Breadcrumbs: trigger is required when run is provided')
  }

  // Each ancestor segment is a link; only the current (last) page is plain
  // text with aria-current="page". Static filler labels like "触发器"/"运行记录"
  // are intentionally dropped — names already convey what each level is.
  return (
    <nav
      aria-label="面包屑"
      className={`flex items-center gap-1.5 text-sm text-muted-foreground ${className || ''}`}
    >
      <Link to="/pipelines" className="truncate hover:text-foreground">
        流水线
      </Link>
      <Separator />

      {trigger ? (
        <Link
          to={`/pipelines/${pipeline.id}`}
          className="max-w-[14rem] truncate hover:text-foreground"
          title={pipeline.name}
        >
          {pipeline.name}
        </Link>
      ) : (
        <span className="max-w-[16rem] truncate font-medium text-foreground" aria-current="page" title={pipeline.name}>
          {pipeline.name}
        </span>
      )}

      {trigger && (
        <>
          <Separator />
          {run ? (
            <Link
              to={`/pipelines/${pipeline.id}/triggers/${trigger.id}`}
              className="max-w-[14rem] truncate hover:text-foreground"
              title={trigger.name}
            >
              {trigger.name}
            </Link>
          ) : (
            <span className="max-w-[16rem] truncate font-medium text-foreground" aria-current="page" title={trigger.name}>
              {trigger.name}
            </span>
          )}
        </>
      )}

      {run && (
        <>
          <Separator />
          <span className="font-medium text-foreground" aria-current="page">
            #{run.id}
          </span>
        </>
      )}
    </nav>
  )
}

export default Breadcrumbs
