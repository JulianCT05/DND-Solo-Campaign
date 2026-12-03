export default function QuestPanel({ view }) {
  if (!view) return null;
  return (
    <section className="panel quest-panel">
      <div className="panel-top"><span className="eyebrow">{view.title}</span><h2>Quest Journal</h2></div>
      <div className="quest-content">
        {view.beat && <p><strong>Now:</strong> {view.beat}</p>}
        {view.hint && <p className="quest-hint"><strong>Next step:</strong> {view.hint}</p>}
        <h3>Objectives</h3>
        <ul>{view.objectives.map(o => <li key={o.text}><span>{o.text}{o.optional ? ' (optional)' : ''}</span><b className={`quest-status quest-${o.status}`}>{o.status}</b></li>)}</ul>
        {view.clues.length > 0 && <><h3>Clues found</h3><ul className="quest-clues">{view.clues.map(c => <li key={c}>{c}</li>)}</ul></>}
        {view.ending && <p><strong>Ending:</strong> {view.ending}</p>}
      </div>
    </section>
  );
}
