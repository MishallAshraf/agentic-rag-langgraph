import { credits, recordedOn, takes } from './replay'

const dates = recordedOn.join(' and ')
const short = (text: string) => (text.length > 28 ? `${text.slice(0, 26)}…` : text)

/** Says plainly that this is a recording, how it was kept, whose material it quotes, and where
 *  the live project lives. */
export default function ReplayBanner() {
  return (
    <div className="replay-banner" role="note">
      <span>
        <strong>Replay demo.</strong>
        <span className="long"> The real frontend, playing back real answers recorded from the running
        app on {dates}, unedited. Every step and source is real; nothing is generated live.</span>
        <span className="short"> Real answers recorded on {dates}, unedited.</span>
        {takes.length > 0 && (
          <span className="long"> {takes.map((c) => `"${short(c.messages[0])}" kept after ${c.takes} ${
            c.takes === 1 ? 'take' : 'takes'}`).join('; ')}.</span>
        )}
        {credits.map((c) => (
          <span key={c.url}> Textbook: <a href={c.url}>{c.text}</a>.</span>
        ))}
      </span>
      <a href="https://mishallashraf.github.io/">← Mishal Ashraf</a>
    </div>
  )
}
