import { QuestionMarkCircleIcon } from '@heroicons/react/24/outline'
import { JSONSchema7, JSONSchema7TypeName } from 'json-schema'
import React, { useCallback, useState } from 'react'

import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from '@/components/ui/tooltip'

import RangeSlider from './RangeSlider'

interface Props {
  schema: JSONSchema7
  errors?: Record<string, string>
}

interface FieldDefinition {
  defaultValue: string | undefined
  label: string
  name: string
  required: boolean
  type: JSONSchema7TypeName | 'enum'
  value: JSONSchema7
}

type FieldType = 'checkbox' | 'range' | 'number' | 'select' | 'text'

/**
 * Radix Select is a button-based, controlled component that does NOT participate
 * in native form/FormData submission. The rest of this form (and ManualRunDialog)
 * relies on `new FormData(form).entries()` to collect params by `name`, so we
 * render a hidden native `<input name>` mirroring the selected value to preserve
 * the exact submission contract.
 */
const EnumSelect: React.FC<{ field: FieldDefinition }> = ({ field }) => {
  const options = (field.value.enum ?? []).map((item) => item?.toString() ?? '')
  const [value, setValue] = useState(field.defaultValue ?? options[0] ?? '')

  return (
    <>
      {/* hidden form-submittable field — keeps `new FormData(form)` working */}
      <input type="hidden" name={field.name} value={value} />
      <Select value={value} onValueChange={setValue}>
        <SelectTrigger>
          <SelectValue placeholder="请选择" />
        </SelectTrigger>
        <SelectContent>
          {options.map((item) => (
            <SelectItem key={item} value={item}>
              {item}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </>
  )
}

const renderers: Record<
  FieldType,
  (field: FieldDefinition) => React.ReactElement
> = {
  checkbox: (field: FieldDefinition) => {
    return (
      <div className="flex items-center mb-4">
        <input
          id={`${field.name}_hidden`}
          name={field.name}
          type="hidden"
          checked={true}
          readOnly={true}
          value="false"
        />
        <input
          id={field.name}
          name={field.name}
          type="checkbox"
          defaultChecked={field.defaultValue === 'true'}
          className="w-4 h-4 accent-primary bg-card rounded border-border cursor-pointer"
        />

        <label htmlFor={field.name} className="pl-2 cursor-pointer">
          <span className="text-sm text-foreground">{field.label}</span>
        </label>
      </div>
    )
  },
  number: (field: FieldDefinition) => {
    const minimum = field.value.minimum ?? field.value.exclusiveMinimum
    const maximum = field.value.maximum ?? field.value.exclusiveMaximum

    return (
      <Input
        type="number"
        name={field.name}
        min={minimum}
        max={maximum}
        defaultValue={field.defaultValue}
        required={field.required}
        placeholder="请输入"
      />
    )
  },
  range: (field: FieldDefinition) => {
    const minimum = field.value.minimum ?? field.value.exclusiveMinimum ?? 0
    const maximum = field.value.maximum ?? field.value.exclusiveMaximum ?? 0

    const step = field.type === 'number' ? (maximum - minimum) / 10 : 1
    return (
      <RangeSlider
        name={field.name}
        label={field.label}
        min={minimum}
        max={maximum}
        step={step}
        defaultValue={field.defaultValue}
        required={field.required}
      />
    )
  },
  select: (field: FieldDefinition) => {
    return <EnumSelect field={field} />
  },
  text: (field: FieldDefinition) => {
    const inputType = field.value.format === 'password' ? 'password' : 'text'
    return (
      <Input
        type={inputType}
        name={field.name}
        placeholder={field.label}
        defaultValue={field.defaultValue}
      />
    )
  },
}

const renderField = (field: FieldDefinition) => {
  let fieldType: FieldType = 'text'

  if (field.type === 'number' || field.type === 'integer') {
    const minimum = field.value.minimum ?? field.value.exclusiveMinimum
    const maximum = field.value.maximum ?? field.value.exclusiveMaximum

    if (minimum !== undefined && maximum !== undefined) {
      fieldType = 'range'
    } else {
      fieldType = 'number'
    }
  } else if (field.type === 'enum') {
    fieldType = 'select'
  } else if (field.type === 'boolean') {
    fieldType = 'checkbox'
  }

  return renderers[fieldType](field)
}

const JsonSchemaForm: React.FC<Props> = ({ errors = {}, schema }) => {
  const resolveDefinition = useCallback(
    (ref: string) => {
      const defs = schema.definitions || schema.$defs

      if (!defs) {
        return
      }

      const refName = ref.split('/').pop()!
      return defs[refName] as JSONSchema7
    },
    [schema]
  )

  const properties = schema.properties

  if (!properties) {
    return (
      <span className="text-sm text-muted-foreground mt-4">
        该流水线没有输入参数,但你仍然可以运行它!
      </span>
    )
  }

  const inputFields = Object.entries(properties).map(([key, _value]) => {
    if (typeof _value === 'boolean') {
      return
    }

    let value = _value
    let defaultValue: string | undefined
    const label = value.title || key

    if (_value.allOf) {
      const multi_values = _value.allOf[0] as JSONSchema7
      defaultValue = _value.default?.toString()

      if (multi_values.$ref) {
        const def = resolveDefinition(multi_values.$ref)
        if (def) {
          value = def
        }
      }
    } else if (_value.$ref) {
      const def = resolveDefinition(_value.$ref)
      if (def) {
        value = def
      }
    } else {
      defaultValue = value.default?.toString()
    }

    const type =
      (value.enum
        ? 'enum'
        : Array.isArray(value.type)
        ? value.type[0]
        : value.type) || 'string'
    const required = schema.required?.includes(key) ?? false

    const component = renderField({
      defaultValue,
      label,
      name: key,
      required,
      type,
      value,
    })

    return (
      <div key={key} className="space-y-1">
        <div className="flex mb-2 justify-between">
          <Label className="text-sm font-medium">
            {label}
            {required && ' *'}
          </Label>

          {value.description && (
            <TooltipProvider delayDuration={150}>
              <Tooltip>
                <TooltipTrigger asChild>
                  <QuestionMarkCircleIcon className="h-4 w-4 text-muted-foreground" />
                </TooltipTrigger>
                <TooltipContent>{value.description}</TooltipContent>
              </Tooltip>
            </TooltipProvider>
          )}
        </div>
        {component}

        {errors[key] && (
          <span className="text-sm text-danger mt-1 block">{errors[key]}</span>
        )}
      </div>
    )
  })

  return <div className="flex gap-6 flex-col items-stretch">{inputFields}</div>
}

export default JsonSchemaForm
