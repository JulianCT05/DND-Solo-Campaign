const pretty = id => String(id).replaceAll('_', ' ').replace(/\b\w/g, c => c.toUpperCase());

export default function QuestPanel({ story }) {
  if (!story) return null;
  const objectives = Object.entries(story.objectives || {}).filter(([,status]) => status !== 'hidden');
  return (
    <section className="panel quest-panel">
      <div className="panel-top"><span className="eyebrow">Campaign progress</span><h2>Quest Journal</h2></div>
      <div className="quest-content">
        {story.current_beat && <p><strong>Story beat:</strong> {pretty(story.current_beat)}</p>}
        <h3>Objectives</h3>
        {objectives.length ? (
          <ul>{objectives.map(([id,status]) => <li key={id}><span>{pretty(id)}</span><b className={`quest-status quest-${status}`}>{pretty(status)}</b></li>)}</ul>
        ) : <p className="tiny">No visible objectives yet.</p>}
        <p className="tiny">Clues found: {story.clues_found?.length || 0}</p>
        {story.ending_id && <p><strong>Ending:</strong> {pretty(story.ending_id)}</p>}
      </div>
    </section>
  );
}
