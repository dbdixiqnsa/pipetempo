import { Input } from '@/components/ui/input'
import React from 'react'

// shadcn `Input` types `type` strictly against the standard HTML input type
// union, which includes `datetime-local` and `time` natively -- but we keep the
// cast here (now a near-no-op) so any caller that has been relying on a widened
// prop type continues to compile, and to preserve the original "this is just a
// typed TextInput/Input" intent. The DOM `type` is forwarded verbatim, so the
// datetime/time pickers render identically and align in height with adjacent
// `Input`s.
const DateTimeInput = Input as unknown as React.FC<
  React.InputHTMLAttributes<HTMLInputElement>
>

export default DateTimeInput
