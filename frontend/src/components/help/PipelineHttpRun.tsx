import { QuestionMarkCircleIcon } from '@heroicons/react/24/outline'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useState } from 'react'
import { PrismLight as SyntaxHighlighter } from 'react-syntax-highlighter'
import {
  oneLight as lightTheme,
  atomDark as darkTheme,
} from 'react-syntax-highlighter/dist/esm/styles/prism'
import ts from 'react-syntax-highlighter/dist/esm/languages/prism/typescript'
import py from 'react-syntax-highlighter/dist/esm/languages/prism/python'

import CopyButton from '@/components/CopyButton'
import Dialog from '@/components/Dialog'
import { getPipelineRunUrl } from '@/repository'

interface Props {
  pipelineId: string
  triggerId?: string
}

SyntaxHighlighter.registerLanguage('ts', ts)
SyntaxHighlighter.registerLanguage('py', py)

const PipelineHttpRun: React.FC<Props> = ({ pipelineId, triggerId }) => {
  const [open, setOpen] = useState(false)
  const isDark = document.documentElement.classList.contains('dark')

  const SNIPPETS = [
    {
      language: 'python',
      name: 'Python',
      code: `import httpx

httpx.post('${getPipelineRunUrl(pipelineId)}', json={${
        triggerId ? `\n  "trigger_id": "${triggerId}",` : ''
      }
  "params": {
    "name": "value",
  }
})`,
    },
    {
      language: 'js',
      name: 'JavaScript',
      code: `fetch('${getPipelineRunUrl(pipelineId)}', {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
  },
  body: JSON.stringify({${triggerId ? `\n    trigger_id: '${triggerId}',` : ''}
    params: {},
  }),
})`,
    },
  ]

  return (
    <>
      <Button
        variant="outline"
        size="sm"
        aria-label="通过 HTTP 请求运行"
        onClick={() => setOpen(true)}
      >
        <QuestionMarkCircleIcon className="h-4 w-4" />
      </Button>

      <Dialog
        isOpen={open}
        title="通过 HTTP 请求运行"
        subtitle="你可以通过 HTTP 请求来运行流水线和触发器"
        onClose={() => setOpen(false)}
      >
        <Tabs defaultValue={SNIPPETS[0].name} className="mt-6">
          <TabsList>
            {SNIPPETS.map((snippet) => (
              <TabsTrigger key={snippet.name} value={snippet.name}>
                {snippet.name}
              </TabsTrigger>
            ))}
          </TabsList>
          {SNIPPETS.map((snippet) => (
            <TabsContent key={snippet.name} value={snippet.name}>
              <div className="group relative mt-4">
                <SyntaxHighlighter
                  language={snippet.language}
                  style={isDark ? darkTheme : lightTheme}
                  customStyle={{ borderRadius: 8, fontSize: 14 }}
                >
                  {snippet.code}
                </SyntaxHighlighter>

                <CopyButton
                  content={snippet.code}
                  className="absolute right-2 top-2 rounded p-2 opacity-0 transition-opacity bg-slate-200/80 dark:bg-slate-800/80 group-hover:opacity-100"
                />
              </div>
            </TabsContent>
          ))}
        </Tabs>
      </Dialog>
    </>
  )
}

export default PipelineHttpRun
