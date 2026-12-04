// How many saved tutor answers still show raw Markdown or LaTeX symbols once the chat renders them?
// Camillo Phase 2, "Math on screen".
//
//   node scripts/raw_symbols.mjs <answers.json> [label]
//
// answers.json: a list of objects with an "answer" field (the tutor answers a benchmark saved,
// e.g. camillo/bench/cache/math_live_with-tool.json). Each answer is rendered by src/markdown.tsx,
// the component the chat uses, through Vite's own server-side loader (no extra packages), and the
// visible text is searched for symbols a student should never see.

import { readFileSync } from 'node:fs'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const RAW = {
  bold: /\*\*|__/,
  italic: /(^|[\s(])\*[^\s*][^*]*\*(?=[\s).,:;!?]|$)/m,
  code: /`/,
  dollar: /\$(?=\S)[^$\n]*\S\$(?!\d)|\$\$/, // $...$ math, not money ("a $80 bill")
  latex: /\\[a-zA-Z]+|\\[()[\]]/,
  heading: /^#{1,6}\s/m,
  table: /\|\s*:?-{3,}/,
}

const check = process.argv.includes('--check')
const [path, label = path] = process.argv.slice(2).filter((a) => a !== '--check')
const answers = JSON.parse(readFileSync(path, 'utf-8')).map((r) => r.answer).filter(Boolean)
const vite = await createServer({ server: { middlewareMode: true }, appType: 'custom', logLevel: 'error' })
try {
  const { Text } = await vite.ssrLoadModule('/src/markdown.tsx')
  const visible = (html) => html
    .replace(/<br\s*\/?>|<\/(p|li|h\d)>/g, '\n')
    .replace(/<[^>]+>/g, '')
    .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#x27;/g, "'").replace(/&amp;/g, '&')
  const found = Object.fromEntries(Object.keys(RAW).map((k) => [k, 0]))
  const examples = []
  let withRaw = 0
  for (const answer of answers) {
    const text = visible(renderToStaticMarkup(createElement(Text, { text: answer })))
    const kinds = Object.entries(RAW).filter(([, re]) => re.test(text)).map(([k]) => k)
    kinds.forEach((k) => found[k]++)
    if (kinds.length) {
      withRaw++
      const line = text.split('\n').find((l) => kinds.some((k) => RAW[k].test(l))) ?? ''
      if (examples.length < 12) examples.push(`${kinds.join(',')}: ${line.trim().slice(0, 100)}`)
    }
  }
  console.log(JSON.stringify({ label, answers: answers.length, answers_with_raw_symbols: withRaw, by_kind: found, examples }, null, 1))
  if (check) {
    // The test (npm run check:math, on scripts/fixtures/tutor_answers.json: saved tutor answers):
    // no raw symbols, every \frac stacked, every ``` block preformatted, and money left as text.
    const html = answers.map((a) => renderToStaticMarkup(createElement(Text, { text: a }))).join('\n')
    const problems = [
      withRaw && `${withRaw} answer(s) show raw symbols`,
      (html.match(/class="frac"/g) ?? []).length < answers.join('').split('\\frac').length - 1 && 'a \\frac is not stacked',
      answers.some((a) => a.includes('```')) && !html.includes('<pre>') && 'a ``` block is not preformatted',
      answers.some((a) => /\$\d/.test(a) && !a.includes('\\')) && !/\$\d/.test(visible(html)) && 'money ($80) was lost',
    ].filter(Boolean)
    if (problems.length) {
      console.error(`FAILED: ${problems.join('; ')}`)
      process.exitCode = 1
    } else console.log('OK: every saved answer renders without raw symbols')
  }
} finally {
  await vite.close()
}
