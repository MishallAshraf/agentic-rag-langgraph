// Model text as React elements: paragraphs, headings, lists, **bold**, *italics*, `code`, code
// blocks and math. Moved here from Chat.tsx (Step 12) so it can be measured on its own; math and
// italics added for Camillo Phase 2, "Math on screen" (scripts/raw_symbols.mjs measures it).
//
// Never interpreted as HTML: everything becomes React text and elements, so a model (or a document
// it quotes) cannot inject markup. Math is the small part of LaTeX a prealgebra tutor writes
// (fractions, ×, ÷, powers, roots), turned into elements by hand: no math library to download.
import type { ReactNode } from 'react'

const SYMBOLS: Record<string, string> = {
  times: '×', div: '÷', cdot: '·', pm: '±', mp: '∓', neq: '≠', ne: '≠', le: '≤', leq: '≤', ge: '≥', geq: '≥',
  approx: '≈', lt: '<', gt: '>', infty: '∞', pi: 'π', degree: '°', circ: '°', to: '→', rightarrow: '→',
  Rightarrow: '⇒', implies: '⇒', ldots: '…', cdots: '⋯', dots: '…', quad: '  ', qquad: '    ', percent: '%',
}
const SPACES: Record<string, string> = { ',': ' ', ';': ' ', ':': ' ', '!': '', ' ': ' ' }
const DROP = new Set(['left', 'right', 'displaystyle', 'big', 'Big', 'bigg', 'Bigg'])
const TEXT = new Set(['text', 'mathrm', 'textbf', 'mathbf', 'textit', 'mathit', 'operatorname'])
const FRAC = new Set(['frac', 'dfrac', 'tfrac'])

/** The group at src[i]: {…} (balanced), or one character. Returns [content, next index]. */
function group(src: string, i: number): [string, number] {
  while (src[i] === ' ') i++
  if (src[i] !== '{') return [src[i] ?? '', i + 1]
  let depth = 0
  for (let j = i; j < src.length; j++) {
    if (src[j] === '{') depth++
    else if (src[j] === '}' && --depth === 0) return [src.slice(i + 1, j), j + 1]
  }
  return [src.slice(i + 1), src.length]
}

/** A small piece of LaTeX as elements: \frac{a}{b} stacked, symbols as characters, ^ and _ raised and lowered. */
function latex(src: string): ReactNode[] {
  const out: ReactNode[] = []
  let text = ''
  const flush = () => { if (text) { out.push(text); text = '' } }
  let i = 0
  while (i < src.length) {
    const c = src[i]
    if (c === '\\') {
      const name = src.slice(i + 1).match(/^[a-zA-Z]+/)?.[0]
      if (!name) {  // \, \; \% \{ and the like
        const next = src[i + 1] ?? ''
        text += next in SPACES ? SPACES[next] : next
        i += 2
        continue
      }
      i += 1 + name.length
      if (FRAC.has(name)) {
        const [num, a] = group(src, i)
        const [den, b] = group(src, a)
        i = b
        flush()
        out.push(<span className="frac" key={out.length}><span>{latex(num)}</span><span>{latex(den)}</span></span>)
      } else if (name === 'sqrt') {
        const [inner, next] = group(src, i)
        i = next
        flush()
        out.push(<span key={out.length}>√<span className="sqrt">{latex(inner)}</span></span>)
      } else if (TEXT.has(name)) {
        const [inner, next] = group(src, i)
        i = next
        text += inner
      } else if (!DROP.has(name)) {
        text += SYMBOLS[name] ?? name  // an unknown command shows its name, never a backslash
      }
    } else if (c === '^' || c === '_') {
      const [inner, next] = group(src, i + 1)
      i = next
      flush()
      out.push(c === '^' ? <sup key={out.length}>{latex(inner)}</sup> : <sub key={out.length}>{latex(inner)}</sub>)
    } else if (c === '{' || c === '}') {
      i++  // grouping only
    } else {
      text += c
      i++
    }
  }
  flush()
  return out
}

// Math ($…$, $$…$$, \(…\), \[…\]), `code`, **bold** and *italics* inside a line. A "$" pair is math
// when it holds a LaTeX command, or opens and closes on non-space characters and isn't followed by a digit, so money
// ("a $80 bill and $20 off") stays text. "3*4*5" is not italics.
const INLINE = /(\$\$[^$]+\$\$|\\\(.+?\\\)|\\\[.+?\\\]|\$[^$\n]*\\[a-zA-Z][^$\n]*\$|\$(?=\S)[^$\n]*?\S\$(?!\d)|\$[^\s$]\$(?!\d)|`[^`]+`|\*\*.+?\*\*|(?<![\w*])\*[^\s*](?:[^*\n]*?[^\s*])?\*(?![\w*]))/g

function inline(text: string): ReactNode[] {
  const out: ReactNode[] = []
  let last = 0
  for (const m of text.matchAll(INLINE)) {
    const part = m[0]
    if (m.index > last) out.push(text.slice(last, m.index))
    const key = out.length
    if (part.startsWith('$$')) out.push(<span className="math" key={key}>{latex(part.slice(2, -2))}</span>)
    else if (part.startsWith('\\(') || part.startsWith('\\[')) out.push(<span className="math" key={key}>{latex(part.slice(2, -2))}</span>)
    else if (part.startsWith('$')) out.push(<span className="math" key={key}>{latex(part.slice(1, -1))}</span>)
    else if (part.startsWith('`')) out.push(<code key={key}>{part.slice(1, -1)}</code>)
    else if (part.startsWith('**')) out.push(<strong key={key}>{inline(part.slice(2, -2))}</strong>)
    else out.push(<em key={key}>{inline(part.slice(1, -1))}</em>)
    last = m.index + part.length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

function Inline({ text }: { text: string }) {
  return <>{inline(text)}</>
}

const LIST_ITEM = /^([-*•]|\d+[.)])\s+/
type Group = { kind: 'p' | 'ul' | 'ol'; lines: string[] }

/** Consecutive lines of the same kind: text, bullets or a numbered list. */
function groups(lines: string[]): Group[] {
  const out: Group[] = []
  for (const line of lines) {
    const kind = /^[-*•]\s+/.test(line) ? 'ul' : /^\d+[.)]\s+/.test(line) ? 'ol' : 'p'
    const last = out[out.length - 1]
    if (last && last.kind === kind) last.lines.push(line)
    else out.push({ kind, lines: [line] })
  }
  return out
}

function Prose({ text, prefix }: { text: string; prefix: string }) {
  // Display math written over several lines ($$ … $$, \[ … \]) is joined into one line first.
  text = text.replace(/\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]/g, (_m, a, b) => `$$${(a ?? b).replace(/\s*\n\s*/g, ' ')}$$`)
  const blocks = text.split(/\n{2,}/).map((b) => b.trim()).filter((b) => b && !/^(-{3,}|\*{3,})$/.test(b))
  return (
    <>
      {blocks.flatMap((block, i) => groups(block.split('\n').map((l) => l.trim())).map((g, k) => {
        const key = `${prefix}.${i}.${k}`
        if (g.kind === 'ul' || g.kind === 'ol') {
          const items = g.lines.map((l, j) => <li key={j}><Inline text={l.replace(LIST_ITEM, '')} /></li>)
          // A list split by blank lines keeps its numbering.
          return g.kind === 'ol' ? <ol key={key} start={parseInt(g.lines[0], 10)}>{items}</ol> : <ul key={key}>{items}</ul>
        }
        return (
          <p key={key}>
            {g.lines.map((l, j) => {
              const heading = l.match(/^#{1,6}\s+(.*)$/)
              return <span key={j}>{j > 0 && <br />}{heading ? <strong><Inline text={heading[1]} /></strong> : <Inline text={l} />}</span>
            })}
          </p>
        )
      }))}
    </>
  )
}

/** Model text, shown safely: ``` blocks as preformatted text (a column sum), the rest as prose. */
export function Text({ text }: { text: string }) {
  const parts = text.split(/```[^\n`]*\n?([\s\S]*?)```/)
  return (
    <>
      {parts.map((part, i) => i % 2
        ? <pre key={i}><code>{part.replace(/\n$/, '')}</code></pre>
        : <Prose key={i} text={part} prefix={String(i)} />)}
    </>
  )
}
