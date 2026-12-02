export default function StoryPanel({ state, messages }) {
  return (
    <section className="panel story-panel" aria-labelledby="story-title">
      <div className="panel-top">
        <span className="eyebrow">The adventure</span>
        <h2 id="story-title">Dungeon Master's Story</h2>
        <p className="tiny">Narration and NPC dialogue from the same DM workflow used by play_cli.py.</p>
      </div>
      {state?.summary?.text && (
        <div className="story-summary"><strong>Adventure summary</strong><p>{state.summary.text}</p></div>
      )}
      <div className="story-history" aria-live="polite">
        {messages.length ? messages.map(message => (
          <article key={message.id} className={`story-entry story-${message.kind}`}>
            <div className="story-speaker">{message.who}</div>
            <p>{message.text}</p>
            {message.dice?.length > 0 && (
              <ul className="narration-dice">{message.dice.map((die, i) => <li key={i}>🎲 {typeof die === 'string' ? die : JSON.stringify(die)}</li>)}</ul>
            )}
          </article>
        )) : <p className="empty">Start a game and enter a command to follow the story.</p>}
      </div>
    </section>
  );
}
