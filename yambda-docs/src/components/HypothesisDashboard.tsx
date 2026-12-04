import { useEffect, useState, type ReactNode } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, ErrorBar, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import snapshot from '../content/hypothesis-dashboard.json'
import '../hypothesis-dashboard.css'

const { raw, baseline, skip, feedback, firstDay } = snapshot
const result = skip.analysis
const skipCounts = skip.counts
const feedbackCounts = feedback.counts
const integer = new Intl.NumberFormat('ru-RU')
const decimal = (n: number, digits = 2) => n.toLocaleString('ru-RU', { minimumFractionDigits: digits, maximumFractionDigits: digits }).replace('-', '−')
const percent = (n: number) => `${decimal(n * 100)}%`
const signed = (n: number, digits = 2) => `${n > 0 ? '+' : ''}${decimal(n, digits)}`
const pp = (n: number) => `${signed(n * 100)} п.п.`
const interval = (bounds: number[]) => bounds.map(n => signed(n * 100)).join(' … ')
const count = (n: number) => integer.format(n)

type Point = { group: string; value: number; detail?: string; highlighted?: boolean; error?: [number, number] }
type Unit = 'count' | 'percent' | 'cosine' | 'pp'
const formats: Record<Unit, (value: number) => string> = {
  count,
  percent: value => `${decimal(value)}%`,
  cosine: value => decimal(value, 3),
  pp: value => `${signed(value)} п.п.`,
}

function Chart({ data, unit, domain, width = 103 }: { data: Point[]; unit: Unit; domain?: [number, number]; width?: number }) {
  const withInterval = data.some(point => point.error)
  const format = formats[unit]
  const ticks = unit === 'percent' ? (domain?.[1] === 75 ? [0, 25, 50, 75] : [0, 10, 20, 30])
    : unit === 'cosine' ? [0, .1, .2, .3, .4, .5]
    : unit === 'pp' ? [-.4, 0, .5, 1]
    : undefined
  const compact = (value: number) => {
    if (unit === 'count') return new Intl.NumberFormat('ru-RU', { notation: 'compact', maximumFractionDigits: 1 }).format(value)
    if (unit === 'cosine') return decimal(value, 1)
    if (unit === 'pp') return signed(value, 1)
    return `${decimal(value, 0)}%`
  }
  return <figure className="hyp-chart">
    <div className="hyp-plot" style={{ height: Math.max(175, data.length * 38 + 32) }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 6, right: 16, bottom: 0, left: 0 }} barSize={17} accessibilityLayer>
          <CartesianGrid horizontal={false} stroke="var(--border)" strokeDasharray="3 4" />
          <XAxis type="number" domain={domain ?? [0, 'auto']} ticks={ticks} tickCount={5} tickFormatter={compact} tickLine={false} axisLine={false} tick={{ fill: 'var(--muted-foreground)', fontSize: 11 }} />
          <YAxis type="category" dataKey="group" width={width} tickLine={false} axisLine={false} tick={{ fill: 'var(--foreground)', fontSize: 11 }} interval={0} />
          <Tooltip cursor={{ fill: 'var(--muted)' }} content={({ active, payload }) => {
            const point = payload?.[0]?.payload as Point | undefined
            if (!active || !point) return null
            return <div className="hyp-tooltip">
              <strong>{point.group} · {format(point.value)}</strong>
              {point.detail && <div>{point.detail}</div>}
            </div>
          }} />
          {withInterval && <ReferenceLine x={0} stroke="var(--muted-foreground)" strokeDasharray="4 4" />}
          <Bar dataKey="value" isAnimationActive={false} radius={3}>
            {data.map(point => <Cell key={point.group} fill={point.highlighted === false ? 'var(--chart-secondary)' : 'var(--chart-primary)'} />)}
            {withInterval && <ErrorBar dataKey="error" direction="x" width={4} stroke="var(--foreground)" strokeWidth={1.4} />}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
    <details className="hyp-chart-values">
      <summary>Точные значения</summary>
      <dl>{data.map(point => <div key={point.group}>
        <dt>{point.group}</dt><dd>{format(point.value)}{point.detail && <small>{point.detail}</small>}</dd>
      </div>)}</dl>
    </details>
  </figure>
}

function Choices<T extends string>({ label, items, selected, onSelect }: {
  label: string; items: readonly T[]; selected: T; onSelect: (item: T) => void
}) {
  return <div className="hyp-segmented" role="group" aria-label={label}>{items.map(item =>
    <button key={item} type="button" aria-pressed={selected === item} onClick={() => onSelect(item)}>{item}</button>
  )}</div>
}

function Card({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return <article className="hyp-card"><h3>{title}</h3><p>{description}</p>{children}</article>
}

const depthLabels = ['0–10%', '>10–50%', '>50%']
const recencyLabels = ['До суток', '1–7 дней', '7–28 дней', '28–56 дней']
const dayLabels = ['До 30 мин', '30 мин – 2 ч', '2–6 ч', '6–24 ч']

function contrastPoints(rows: { difference: number; ci: number[] }[], labels: string[], detail: (i: number) => string): Point[] {
  return rows.map(({ difference, ci }, i) => ({
    group: labels[i],
    value: difference * 100,
    error: [(difference - ci[0]) * 100, (ci[1] - difference) * 100],
    detail: `95%-й интервал: ${interval(ci)} п.п. · ${detail(i)}`,
    highlighted: i === 0,
  }))
}

export default function HypothesisDashboard({ anchor }: { anchor?: string }) {
  const [channel, setChannel] = useState<'Рекомендации' | 'Органика'>('Рекомендации')
  const [reaction, setReaction] = useState<'Лайк' | 'Дизлайк'>('Лайк')
  const [skipWindow, setSkipWindow] = useState<'7 суток' | '30 минут'>('7 суток')
  const [pairsKind, setPairsKind] = useState<'Все реакции' | 'Дизлайк после скипа'>('Все реакции')
  const [recency, setRecency] = useState<'Лайк после лайка' | 'Дизлайк после дизлайка'>('Лайк после лайка')
  useEffect(() => {
    if (anchor) document.getElementById(anchor)?.scrollIntoView()
  }, [anchor])

  const depths = baseline.filter(row => row.channel === (channel === 'Рекомендации' ? 0 : 1))
  const depthTotal = depths.reduce((sum, row) => sum + row.n, 0)
  const reactionIndex = reaction === 'Лайк' ? 1 : 0
  const dayPairs = firstDay.windows.reduce((sum, row) => sum + row.pairs[0] + row.pairs[1], 0)
  const skipGroup = skipWindow === '7 суток' ? result.quartiles : result.within_30m_quartiles
  const comparison = skipWindow === '7 суток' ? result.main : result.within_30m
  const geometry = pairsKind === 'Все реакции' ? feedback.geometry.all : feedback.geometry.fast_dislikes
  const geometryLabels = pairsKind === 'Все реакции' ? ['Лайк и дизлайк', 'Два дизлайка', 'Два лайка'] : ['С лайком', 'С дизлайком']
  const geometryOrder = pairsKind === 'Все реакции' ? [1, 0, 2] : [1, 0]
  const temporal = feedback.temporal[recency === 'Лайк после лайка' ? 'liked' : 'disliked']

  return <div className="hyp-dashboard">
    <nav className="hyp-jumps" aria-label="Разделы дашборда">
      <a href="#hypothesis-dashboard/исходные-данные">Исходные данные</a>
      <a href="#hypothesis-dashboard/отбор">Отбор выборок</a>
      <a href="#hypothesis-dashboard/результаты">Результаты</a>
    </nav>

    <section aria-labelledby="исходные-данные">
      <h2 id="исходные-данные">Исходные данные</h2>
      <p className="hyp-section-lead">Смотрим, что есть в Yambda-50M и с какими распределениями начинаем расчёты.</p>
      <dl className="hyp-metrics">
        <div><dt>Событий в Yambda</dt><dd>{count(raw.events.reduce((sum, row) => sum + Number(row[1]), 0))}</dd></div>
        <div><dt>Пользователей в Yambda</dt><dd>{count(raw.users)}</dd></div>
        <div><dt>Пользователей в анализе реакций</dt><dd>{count(feedbackCounts.sample[1])}</dd></div>
      </dl>
      <div className="hyp-grid">
        <Card title="Глубина первых прослушиваний" description={`${count(depthTotal)} однозначных первых прослушиваний треков в выбранном канале. Для эксперимента со скипами взяли рекомендации с глубиной 0–10%.`}>
          <Choices label="Канал прослушивания" items={['Рекомендации', 'Органика']} selected={channel} onSelect={setChannel} />
          <Chart unit="percent" width={76} domain={[0, 75]} data={depths.map((row, i) => ({
            group: depthLabels[i], value: row.n / depthTotal * 100, detail: `${count(row.n)} прослушиваний`,
            highlighted: i === 0 && channel === 'Рекомендации',
          }))} />
        </Card>
        <Card title="Лайки и дизлайки до отбора" description={`Все явные реакции в историях ${count(feedbackCounts.sample[1])} пользователей. Эта выборка содержит ${count(feedbackCounts.sample[0])} событий.`}>
          <Chart unit="count" width={76} domain={[0, 100000]} data={[
            { group: 'Лайки', value: feedbackCounts.raw[1][1] as number },
            { group: 'Дизлайки', value: feedbackCounts.raw[0][1] as number, highlighted: false },
          ]} />
        </Card>
      </div>
    </section>

    <section aria-labelledby="отбор">
      <h2 id="отбор">Отбор выборок</h2>
      <p className="hyp-section-lead">Сначала выбираем события по времени и каналу, затем проверяем, есть ли для треков эмбеддинги.</p>
      <div className="hyp-grid">
        <Card title="Что осталось после быстрого скипа" description="Искали другое рекомендательное прослушивание за семь суток, затем присоединяли векторы.">
          <Chart unit="count" width={115} domain={[0, 80000]} data={[
            { group: 'Быстрые скипы', value: skipCounts.skips, highlighted: false },
            { group: 'Один переход', value: skipCounts.chosen, detail: `${count(skipCounts.no_next)} без перехода, ${count(skipCounts.ambiguous_next)} с несколькими событиями на первой отметке`, highlighted: false },
            { group: 'Оба вектора', value: result.both_embeddings, detail: `${percent(result.coverage)} однозначных переходов` },
          ]} />
          <p className="hyp-note">{count(skipCounts.no_next)} без перехода, {count(skipCounts.ambiguous_next)} с неоднозначным временем, {count(skipCounts.chosen - result.both_embeddings)} без обоих векторов.</p>
        </Card>
        <Card title="Насколько похожи эти переходы" description="Число пар с обоими эмбеддингами по диапазонам косинусной близости. Для сравнения глубины разделили их на четыре равные по размеру группы.">
          <Chart unit="count" width={78} data={snapshot.similarityHistogram.map(row => ({
            group: row.low === -1 ? 'Ниже 0' : `${decimal(row.low, 1)}–${decimal(row.high, 1)}`,
            value: row.count,
            highlighted: row.low >= .6,
          }))} />
          <p className="hyp-note">Границы квартилей: {result.cutoffs.map(value => decimal(value, 3)).join(' · ')}.</p>
        </Card>
        <Card title="От исходных реакций к сравнению треков" description="У каждого пользователя оставили первую однозначную реакцию на трек.">
          <Choices label="Тип исходной реакции" items={['Лайк', 'Дизлайк']} selected={reaction} onSelect={setReaction} />
          <Chart unit="count" width={117} data={[
            { group: 'Все реакции', value: feedbackCounts.raw[reactionIndex][1] as number, highlighted: false },
            { group: 'Первые на трек', value: feedbackCounts.first[reactionIndex][1] },
          ]} />
          <p className="hyp-note">Обе группы вместе: {count(feedbackCounts.reactions_with_embedding)} из {count(feedbackCounts.first.reduce((sum, row) => sum + row[1], 0))} первых реакций с эмбеддингом.</p>
        </Card>
        <Card title="Выборка для сравнения первых суток" description="Из рекомендаций с прошлым лайком берём крайние группы похожести. Для сравнения времени оставляем людей, у которых обе группы есть во всех четырёх окнах.">
          <Chart unit="count" width={124} domain={[0, 180000]} data={[
            { group: 'Лайк за сутки', value: firstDay.scored, highlighted: false },
            { group: 'Крайние группы', value: firstDay.windows.reduce((sum, row) => sum + row.all_users_pairs[0] + row.all_users_pairs[1], 0), highlighted: false },
            { group: 'Общие участники', value: dayPairs, detail: `${count(firstDay.common_users)} пользователей` },
          ]} />
          <p className="hyp-note">Из {count(feedbackCounts.targets)} первых рекомендательных прослушиваний у {count(feedbackCounts.targets_with_embedding)} есть эмбеддинг. В итоговом сравнении {count(firstDay.common_users)} пользователей.</p>
        </Card>
      </div>
      <p className="hyp-reference"><a href="#hypothesis-data">Как подготовили данные</a></p>
    </section>

    <section aria-labelledby="результаты">
      <h2 id="результаты">Результаты экспериментов</h2>
      <p className="hyp-section-lead">Сравниваем глубину после скипа, сходство оценённых треков и частоту новых реакций.</p>
      <div className="hyp-grid">
        <Card title="Глубина после быстрого скипа" description="Доля следующих рекомендаций, прослушанных строго больше чем наполовину. Q1 — самые непохожие, Q4 — самые похожие.">
          <Choices label="Срок следующей рекомендации" items={['7 суток', '30 минут']} selected={skipWindow} onSelect={setSkipWindow} />
          <Chart unit="percent" width={82} domain={[0, 35]} data={skipGroup.map(row => ({
            group: `Q${row.quartile}`, value: row.rate * 100,
            detail: `${count(row.over_half)} из ${count(row.pairs)} пар`, highlighted: row.quartile === 4,
          }))} />
          <p className="hyp-note"><strong>Q4 минус Q1: {pp(comparison.pooled_difference)}.</strong> 95%-й интервал {interval(comparison.pooled_ci)} п.п. Внутри {count(comparison.paired_users)} пользователей разница {pp(comparison.paired_difference)} (95%-й интервал {interval(comparison.paired_ci)} п.п.).</p>
          <p className="hyp-note">За семь суток треки из топ-1% встречались в {percent(result.quartiles[0].popularity_top / result.quartiles[0].pairs)} пар Q1 и {percent(result.quartiles[3].popularity_top / result.quartiles[3].pairs)} пар Q4.</p>
        </Card>
        <Card title="Похожесть треков с одинаковой оценкой" description="Средняя близость по эмбеддингам внутри человека. Сравниваем треки, оценённые на расстоянии до 28 суток.">
          <Choices label="Виды пар реакций" items={['Все реакции', 'Дизлайк после скипа']} selected={pairsKind} onSelect={setPairsKind} />
          <Chart unit="cosine" width={100} domain={[0, .5]} data={geometryOrder.map((category, i) => ({
            group: geometryLabels[i], value: geometry.cosine[category], detail: `${count(geometry.pairs[category])} пар`, highlighted: category !== 1,
          }))} />
          <p className="hyp-note">{pairsKind === 'Все реакции'
            ? <>У {count(geometry.users)} пользователей близость выше, чем у смешанной пары: {signed(geometry.delta[2], 3)} для двух лайков и {signed(geometry.delta[0], 3)} для двух дизлайков.</>
            : <>У {count(geometry.users)} пользователей быстрый дизлайк ближе к другому дизлайку на {signed(geometry.delta[0], 3)} по косинусной шкале. Интервал включает ноль.</>}</p>
        </Card>
        <Card title="Связь с новой реакцией" description="Частота одинаковой реакции у самых похожих рекомендаций минус частота у самых непохожих, в процентных пунктах.">
          <Choices label="Последовательность реакций" items={['Лайк после лайка', 'Дизлайк после дизлайка']} selected={recency} onSelect={setRecency} />
          <Chart unit="pp" domain={[-.4, 1]} data={contrastPoints(temporal.windows, recencyLabels, i => {
            const row = temporal.windows[i]
            return `${percent(row.within_rates[1])} против ${percent(row.within_rates[0])} · ${count(row.users)} пользователей`
          })} />
          <p className="hyp-note">До суток: <strong>{percent(temporal.windows[0].within_rates[1])}</strong> у похожих и <strong>{percent(temporal.windows[0].within_rates[0])}</strong> у непохожих. Линии показывают 95%-е интервалы.</p>
          <p className="hyp-note">На одних и тех же прослушиваниях прибавка за первые сутки минус прибавка для реакции давностью 28–56 дней составила {pp(temporal.change.difference)} (95%-й интервал {interval(temporal.change.ci)} п.п.).</p>
        </Card>
        <Card title="Как меняется сигнал лайка в первые сутки" description="Разница долей по похожести в процентных пунктах. В каждом окне сравниваем одних и тех же пользователей.">
          <Chart unit="pp" domain={[-.4, 1]} data={contrastPoints(firstDay.windows, dayLabels, i => {
            const row = firstDay.windows[i]
            return `${percent(row.rates[1])} против ${percent(row.rates[0])} · ${count(row.pairs[1])} и ${count(row.pairs[0])} пар`
          })} />
          <p className="hyp-note">Самая большая оценка в первые 30 минут: <strong>{pp(firstDay.windows[0].difference)}</strong>. Точное время ослабления пока не установили.</p>
        </Card>
      </div>
      <p className="hyp-reference"><a href="#hypothesis-evidence">Проверка гипотез и исходные расчёты</a> <span>·</span> <a href="#hypothesis-ab">План A/B-теста</a></p>
    </section>
  </div>
}
