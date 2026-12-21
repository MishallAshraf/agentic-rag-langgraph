// The replay demo's script (src/demo/script.ts): which recorded message comes next.
// Runs with plain Node, which reads the TypeScript file by stripping its types:
//     npm run test:replay

import assert from 'node:assert/strict'
import { test } from 'node:test'
import { nextMessages } from '../src/demo/script.ts'

const tutor = [
  { messages: ['3/4 + 1/6?', 'is it 4/10?', '11/12?'], takes: 1 },
  { messages: ['What is a percent?'], takes: 1 },
]
const starters = ['3/4 + 1/6?', 'What is a percent?']

test('no conversations recorded: the unasked questions, as before multi-turn replay', () => {
  const questions = ['Why Chroma?', 'How are answers checked?']
  assert.deepEqual(nextMessages([], questions, []), questions)
  assert.deepEqual(nextMessages([], questions, ['Why Chroma?']), ['How are answers checked?'])
  assert.deepEqual(nextMessages([], questions, questions), [])
})

test('inside a multi-turn conversation: only its next scripted message, in order', () => {
  assert.deepEqual(nextMessages(tutor, starters, ['3/4 + 1/6?']), ['is it 4/10?'])
  assert.deepEqual(nextMessages(tutor, starters, ['3/4 + 1/6?', 'is it 4/10?']), ['11/12?'])
})

test('after a conversation ends: the other starters, then nothing', () => {
  const whole = ['3/4 + 1/6?', 'is it 4/10?', '11/12?']
  assert.deepEqual(nextMessages(tutor, starters, whole), ['What is a percent?'])
  assert.deepEqual(nextMessages(tutor, starters, [...whole, 'What is a percent?']), [])
})

test('a one-turn conversation first, then a multi-turn one in the same chat', () => {
  assert.deepEqual(nextMessages(tutor, starters, ['What is a percent?']), ['3/4 + 1/6?'])
  assert.deepEqual(nextMessages(tutor, starters, ['What is a percent?', '3/4 + 1/6?']), ['is it 4/10?'])
})

test('edge: a message that starts no recorded conversation ends any conversation in progress', () => {
  assert.deepEqual(nextMessages(tutor, starters, ['3/4 + 1/6?', 'something unscripted']), ['What is a percent?'])
  assert.deepEqual(nextMessages(tutor, [], []), [])
})
