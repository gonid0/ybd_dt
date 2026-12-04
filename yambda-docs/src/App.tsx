import { Children, isValidElement, lazy, Suspense, useEffect, useState, type ReactNode } from 'react'
import { AudioLines, BookOpen, ChartNoAxesColumn, Check, ChevronRight, Clipboard, Database, Download, FileText, FlaskConical, ListTree, Menu, Moon, Search, Sun, Target, Terminal } from 'lucide-react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from '@/components/ui/sheet'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { datasetUrl, experiments, headingId, pages, sections, type DocPage } from './content'

const icons = { overview: BookOpen, database: Database, hypotheses: ListTree, 'main-hypothesis': Target, experiments: FlaskConical }
const navigation: string[] = sections.flatMap((section) => [...section.links])
const getPage = (id: string) => pages.find((item) => item.id === id) ?? pages[0]
const HypothesisDashboard = lazy(() => import('./components/HypothesisDashboard'))

function readRoute() {
  const [id, anchor] = window.location.hash.slice(1).split('/', 2)
  try {
    return { id: id || 'overview', anchor: anchor ? decodeURIComponent(anchor) : undefined }
  } catch {
    return { id: id || 'overview' }
  }
}

function asText(children: ReactNode): string {
  return Children.toArray(children).map((child) =>
    isValidElement<{ children?: ReactNode }>(child) ? asText(child.props.children) : String(child)).join('')
}

function CopyButton({ value, label, compact = false }: { value: string; label: string; compact?: boolean }) {
  const [state, setState] = useState<'idle' | 'copied' | 'error'>('idle')
  useEffect(() => {
    if (state === 'idle') return
    const handle = window.setTimeout(() => setState('idle'), 1600)
    return () => window.clearTimeout(handle)
  }, [state])
  return <Button
    variant={compact ? 'ghost' : 'outline'}
    size="sm"
    className="copy-button"
    aria-label={label}
    onClick={async () => {
      try {
        await navigator.clipboard.writeText(value)
        setState('copied')
      } catch {
        setState('error')
      }
    }}
  >
    {state === 'copied' ? <Check /> : <Clipboard />}
    <span aria-live="polite">{state === 'copied' ? 'Скопировано' : state === 'error' ? 'Не скопировано' : label}</span>
  </Button>
}

function CodeBlock({ children }: { children?: ReactNode }) {
  const code = Children.toArray(children)[0]
  const language = isValidElement<{ className?: string }>(code)
    ? code.props.className?.replace('language-', '') || 'Код'
    : 'Код'
  return <div className="code-block">
    <div><span><Terminal size={14} /> {language}</span><CopyButton value={asText(children).trimEnd()} label="Скопировать код" compact /></div>
    <pre tabIndex={0}>{children}</pre>
  </div>
}

function Sidebar({ page, onNavigate }: { page: DocPage; onNavigate?: () => void }) {
  return <nav className="sidebar-nav" aria-label="Разделы документации">
    <Accordion key={page.section} type="multiple" defaultValue={sections.map((section) => section.id)}>
      {sections.map((section) => {
        const Icon = icons[section.id]
        return <AccordionItem key={section.id} value={section.id} className="nav-group">
          <AccordionTrigger className="nav-group-title"><Icon size={16} /><span>{section.label}</span></AccordionTrigger>
          <AccordionContent className="nav-group-content">
            {section.links.map((id) => <a href={`#${id}`} key={id}
              className="side-link" aria-current={page.id === id ? 'page' : undefined} onClick={onNavigate}>
              {id === 'overview' || id === 'experiments' ? 'Введение' : getPage(id).title}
            </a>)}
          </AccordionContent>
        </AccordionItem>
      })}
    </Accordion>
  </nav>
}

function DatabaseDiagram() {
  return <figure className="schema">
    <div className="schema-table schema-events"><strong><Database size={15} /> events</strong><span>event_id · uid · item_id</span></div>
    <div className="schema-row">
      <div className="schema-branch"><span>uid · N:1</span><div className="schema-table"><strong>users</strong><span>uid</span></div></div>
      <div className="schema-branch"><span>item_id · N:1</span><div className="schema-table"><strong>tracks</strong><span>item_id</span></div></div>
    </div>
    <div className="schema-links">
      <span>tracks → связи · 1:N по item_id</span>
      <div className="schema-pairs">
        <div className="schema-table"><strong>track_artists</strong><span>item_id · artist_id</span></div>
        <div className="schema-table"><strong>track_albums</strong><span>item_id · album_id</span></div>
      </div>
    </div>
  </figure>
}

function OverviewCards() {
  const cards = [
    { id: 'database', title: 'База данных', description: 'Схема, ключи и загрузка в DuckDB', icon: Database },
    { id: 'hypotheses', title: 'Гипотезы', description: 'Вопросы, сравнения и метрики', icon: ListTree },
    { id: 'experiments', title: 'Эксперименты', description: 'Результаты и самопроверки', icon: FlaskConical },
    { id: 'hypothesis-dashboard', title: 'Дашборд', description: 'Графики и интерактивные срезы', icon: ChartNoAxesColumn },
  ]
  return <>
    <dl className="stats">
      <div><dt>События</dt><dd>47,8 млн</dd></div>
      <div><dt>Пользователи</dt><dd>10 000</dd></div>
      <div><dt>Треки</dt><dd>934 057</dd></div>
    </dl>
    <div className="cards">
      {cards.map(({ id, title, description, icon: Icon }) => <a className="doc-card" href={`#${id}`} key={id}>
        <Icon size={19} /><div><span>{title}</span><small>{description}</small></div>
      </a>)}
    </div>
  </>
}

function Article({ page, anchor }: { page: DocPage; anchor?: string }) {
  const group = sections.find((section) => section.id === page.section)!
  const index = navigation.indexOf(page.id)
  const previous = navigation[index - 1]
  const next = navigation[index + 1]
  const currentExperiment = experiments.find((item) => item.id === page.id)
  const isDashboard = page.id === 'hypothesis-dashboard'
  return <>
    <div className="article-top">
      <div className="crumb"><span>Документация</span><ChevronRight size={13} /><span>{group.label}</span></div>
      {!isDashboard && <CopyButton key={page.id} value={`# ${page.title}\n\n${page.description}\n\n${page.content}`} label="Копировать Markdown" />}
    </div>
    <header className="article-heading">
      <h1>{page.title}</h1>
      <p>{page.description}</p>
      {currentExperiment && <Badge variant="outline" className="cohort">{currentExperiment.sample}</Badge>}
    </header>
    {page.id === 'overview' && <OverviewCards />}
    {page.materials && <div className="materials">{page.materials.map(({ label, href }) =>
      <Button key={href} asChild variant="outline" size="sm">
        <a href={href} download={href.startsWith('/materials/') || undefined}>
          {href.startsWith('/materials/') ? <Download /> : <ChartNoAxesColumn />}{label}
        </a>
      </Button>)}</div>}
    {isDashboard ? <Suspense fallback={<p role="status">Загружаем графики…</p>}>
      <HypothesisDashboard anchor={anchor} />
    </Suspense> : <div className="prose">
      <Markdown remarkPlugins={[remarkGfm]} components={{
        h2: ({ children }) => {
          const id = headingId(asText(children))
          return <><h2 id={id}>{children}</h2>{page.id === 'database' && id === 'схема-связей' && <DatabaseDiagram />}</>
        },
        pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
        table: ({ children }) => <Table>{children}</Table>,
        thead: ({ children }) => <TableHeader>{children}</TableHeader>,
        tbody: ({ children }) => <TableBody>{children}</TableBody>,
        tr: ({ children }) => <TableRow>{children}</TableRow>,
        th: ({ children }) => <TableHead>{children}</TableHead>,
        td: ({ children }) => <TableCell>{children}</TableCell>,
      }}>{page.content}</Markdown>
    </div>}
    <nav className="article-footer" aria-label="Соседние разделы">
      {previous && <a href={`#${previous}`}><span>Предыдущая</span>{getPage(previous).title}</a>}
      {next && <a href={`#${next}`}><span>Следующая</span>{getPage(next).title}</a>}
    </nav>
  </>
}

export default function App() {
  const [route, setRoute] = useState(readRoute)
  const [searchOpen, setSearchOpen] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [dark, setDark] = useState(() => localStorage.getItem('yambda-docs-theme') === 'dark')
  const page = getPage(route.id)
  const headings = [...page.content.matchAll(/^##\s+(.+)$/gm)].map((match) => match[1])
  const [activeHeading, setActiveHeading] = useState('')
  useEffect(() => {
    const onHashChange = () => setRoute(readRoute())
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setSearchOpen((open) => !open)
      }
    }
    window.addEventListener('hashchange', onHashChange)
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('hashchange', onHashChange)
      window.removeEventListener('keydown', onKey)
    }
  }, [])
  useEffect(() => {
    document.title = `${page.title} — Yambda Docs`
    const heading = route.anchor ? document.getElementById(route.anchor) : null
    if (heading) heading.scrollIntoView()
    else window.scrollTo(0, 0)
  }, [page.title, route])
  useEffect(() => {
    const headings = [...document.querySelectorAll<HTMLElement>('.prose h2')]
    const update = () => {
      const current = headings.findLast((heading) => heading.getBoundingClientRect().top <= 148)
      setActiveHeading(current?.id ?? '')
    }
    update()
    window.addEventListener('scroll', update, { passive: true })
    return () => window.removeEventListener('scroll', update)
  }, [page.id])
  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark)
    localStorage.setItem('yambda-docs-theme', dark ? 'dark' : 'light')
  }, [dark])

  return <>
    <a className="skip" href="#content" onClick={(event) => {
      event.preventDefault()
      document.getElementById('content')?.focus()
    }}>К содержанию</a>
    <header className="site-header">
      <div className="header-main">
        <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
          <SheetTrigger asChild><Button variant="ghost" size="icon" className="menu-button" aria-label="Открыть меню"><Menu /></Button></SheetTrigger>
          <SheetContent side="left" className="mobile-sheet">
            <SheetHeader><SheetTitle>Yambda Docs</SheetTitle><SheetDescription>Разделы документации</SheetDescription></SheetHeader>
            <Sidebar page={page} onNavigate={() => setMenuOpen(false)} />
          </SheetContent>
        </Sheet>
        <a className="brand" href="#overview"><span className="brand-mark"><AudioLines size={20} /></span><span>Yambda <span>Docs</span></span></a>
        <div className="header-actions">
          <Button variant="outline" className="search-trigger" onClick={() => setSearchOpen(true)} aria-label="Поиск по документации">
            <Search /><span>Поиск по документации</span><kbd>⌘ K</kbd>
          </Button>
          <a className="header-link dataset-link" href={datasetUrl}>Датасет</a>
          <a className="header-link dashboard-link" href="#hypothesis-dashboard">Дашборд</a>
          <Button variant="ghost" size="icon" className="theme-button" onClick={() => setDark(!dark)} aria-label={dark ? 'Включить светлую тему' : 'Включить тёмную тему'}>
            {dark ? <Sun /> : <Moon />}
          </Button>
        </div>
      </div>
    </header>
    <div className={page.id === 'hypothesis-dashboard' ? 'layout layout-dashboard' : 'layout'}>
      <aside className="side"><Sidebar page={page} /></aside>
      <main id="content" className="article" tabIndex={-1}><Article page={page} anchor={route.anchor} /></main>
      {headings.length > 0 && <aside className="toc" aria-label="На этой странице">
        <div className="toc-title"><ListTree size={15} /> На этой странице</div>
        {headings.map((title) => {
          const id = headingId(title)
          return <a key={id} href={`#${page.id}/${encodeURIComponent(id)}`}
            aria-current={activeHeading === id ? 'location' : undefined}>{title.replaceAll('\u0060', '')}</a>
        })}
      </aside>}
    </div>
    <footer className="site-footer"><span>Yambda Docs</span><a href={datasetUrl}>Yambda-50M</a></footer>
    <CommandDialog open={searchOpen} onOpenChange={setSearchOpen} title="Поиск по документации" description="Найдите раздел, эксперимент или тему">
      <CommandInput placeholder="Например, возврат или DuckDB…" />
      <CommandList>
        <CommandEmpty>Совпадений нет.</CommandEmpty>
        <CommandGroup heading="Страницы">
          {pages.map((item) => <CommandItem key={item.id} value={item.title}
            keywords={[item.description, item.content]}
            onSelect={() => { window.location.hash = item.id; setSearchOpen(false) }}>
            <FileText size={16} /><span>{item.title}</span>
          </CommandItem>)}
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  </>
}
