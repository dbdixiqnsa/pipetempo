import { Route, Routes } from 'react-router'

import { AppShell } from '@/components/app-shell/AppShell'

const pages = import.meta.glob<React.FC>('./pages/**/[a-z0-9]*.tsx', {
  eager: true,
  import: 'default',
})

const routePath = (filename: string) =>
  filename
    .slice('./pages'.length)
    .replace(/(index)?\.tsx$/, '')
    .split('/')
    .map((part) => part.replace(/\[(.+)\]/, ':$1'))
    .join('/')

const Router = () => (
  <Routes>
    <Route path="/" element={<AppShell />}>
      {Object.entries(pages).map(([filename, Component]) => {
        const path = routePath(filename).replace(/^\//, '')
        return path === '' ? (
          <Route key={filename} index element={<Component />} />
        ) : (
          <Route key={filename} path={path} element={<Component />} />
        )
      })}
    </Route>
  </Routes>
)

export default Router
