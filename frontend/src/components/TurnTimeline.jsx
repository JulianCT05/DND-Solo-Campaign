import { EventDetails, actorName } from './EventDetails';

export default function TurnTimeline({ turns, state }) {
  return (
    <section className="panel timeline-panel" aria-labelledby="turns-title">
      <div className="panel-top">
        <span className="eyebrow">Individual character moves</span>
        <h2 id="turns-title">Character Actions &amp; Dice</h2>
        <p className="tiny">Actions below are separated by the creature acting. Events are drawn from the game's rolling recent-events history.</p>
      </div>
      <div className="turn-list" aria-live="polite">
        {turns.length ? turns.map((turn, index) => (
          <article key={turn.localId || index} className="turn-card">
            <div className="turn-head">
              <div><span className="turn-index">{index + 1}</span><strong>{actorName(turn.actor_id, state)}</strong></div>
              <span className="turn-status">{turn.label || 'Action'}</span>
            </div>
            <ul className="turn-events">{turn.events.filter(e => !/^(story|flags)\./.test(e.field || '')).map((event, i) => <EventDetails key={`${event.seq}-${i}`} event={event} state={state} />)}</ul>
          </article>
        )) : <p className="empty">Character actions and their dice results will appear here after a move.</p>}
      </div>
    </section>
  );
}
