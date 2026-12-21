// The replay demo's script: which recorded message a visitor can send next.
// Kept free of imports so scripts/test_replay.ts can run it with plain Node.

/** A conversation recorded in one thread (scripts/record_demo.py), and how many takes it needed. */
export type Conversation = { messages: string[]; takes: number }

/**
 * The messages a visitor can send next, given what this chat has sent so far.
 *
 * Inside a multi-turn conversation, only its next scripted message: each recorded
 * answer depends on the turns before it, so the order can't change. Otherwise, the
 * conversation starters not sent yet (a one-turn question is a conversation of one).
 */
export function nextMessages(conversations: Conversation[], starters: string[], sent: string[]): string[] {
  let current: string[] | null = null
  let position = 0
  for (const text of sent) {
    if (current && current[position] === text) {
      position += 1
    } else {
      current = conversations.find((c) => c.messages[0] === text)?.messages ?? null
      position = 1
    }
    if (current && position >= current.length) current = null
  }
  if (current) return [current[position]]
  return starters.filter((q) => !sent.includes(q))
}
