import { createRef } from 'react'

interface Props
  extends Omit<
    React.InputHTMLAttributes<HTMLInputElement>,
    'type' | 'onInput'
  > {
  label?: string
}

const RangeSlider: React.FC<Props> = ({ label, ...props }) => {
  const output = createRef<HTMLOutputElement>()

  return (
    <div>
      <input
        type="range"
        onInput={(event) =>
          output.current &&
          (output.current.value = (event.target as HTMLInputElement).value)
        }
        className="w-full cursor-ew-resize appearance-none accent-primary h-2 rounded bg-muted border border-border"
        {...props}
      />

      <div className="grid grid-cols-3 items-baseline">
        <div className="ml-1 inline-block">
          <div
            className="border-r border-border h-2 mx-auto"
            style={{ width: 1 }}
          />
          <span className="text-sm text-muted-foreground">{props.min}</span>
        </div>

        <div className="flex justify-center">
          <span className="text-sm text-foreground">
            <span className="font-semibold">
              <output
                ref={output}
                className="px-2 py-1 rounded bg-muted block truncate text-center"
              >
                {props.defaultValue}
              </output>
            </span>
          </span>
        </div>

        <div className="flex justify-end">
          <div className="mr-1">
            <div
              className="border-r border-border h-2 mx-auto"
              style={{ width: 1 }}
            />
            <span className="text-sm text-muted-foreground">{props.max}</span>
          </div>
        </div>
      </div>
    </div>
  )
}

export default RangeSlider
