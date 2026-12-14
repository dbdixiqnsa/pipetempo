import type { PipelineType } from '@/types'

export default function PipelineTypeField({ value, onChange }: {
  value: PipelineType
  onChange: (value: PipelineType) => void
}) {
  return (
    <fieldset className="space-y-2">
      <legend className="text-sm">流水线类型</legend>
      <div className="grid grid-cols-2 gap-2">
        {(['script', 'service'] as const).map(type => (
          <label key={type} className="flex cursor-pointer items-start gap-2 rounded-md border p-3 has-[:checked]:border-primary">
            <input type="radio" name="pipeline_type" className="mt-1 accent-primary"
              value={type} checked={value === type} onChange={() => onChange(type)} />
            <span className="text-sm">
              {type === 'script' ? '脚本型' : '服务型'}
              <span className="mt-1 block text-xs text-muted-foreground">
                {type === 'script' ? '每次执行一轮后结束' : '单实例持续运行，可手动停止'}
              </span>
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}
