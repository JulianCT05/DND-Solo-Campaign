import { useEffect, useState } from 'react';

export default function ActionComposer({ state, selectedTarget, busy, disabled, onCommand }) {
  const [text, setText] = useState('');
  const [prompt, setPrompt] = useState('');
  const target = (state?.enemies || []).find(e => e.id === selectedTarget && e.alive);

  const canRage = !!state?.party?.find(p => p.controller === 'player')?.resources?.uses?.rage;

  useEffect(() => {
    if (target) setPrompt(`Selected enemy: ${target.name}`);
    else setPrompt('');
  }, [target?.id]);

  function send(e) {
    e.preventDefault();
    const command = text.trim();
    if (!command || disabled || busy) return;
    onCommand(command);
    setText('');
  }

  return (
    <section className="panel command-panel" aria-labelledby="commands-title">
      <div className="panel-top">
        <span className="eyebrow">Your decisions</span>
        <h2 id="commands-title">Make Your Move</h2>
        <p className="tiny">Type one command at a time. Your character is player-controlled; allies and enemies act through the engine.</p>
      </div>
      <div className="prompt-shortcuts">
        <button type="button" onClick={() => onCommand('look around')} disabled={disabled || busy}>Look around</button>
        {canRage && <button type="button" onClick={() => setText('I rage')} disabled={disabled || busy}>Rage</button>}
        <button type="button" onClick={() => setText(target ? `I attack ${target.name}` : 'I attack the nearest enemy')} disabled={disabled || busy}>Attack</button>
        <button type="button" onClick={() => setText('end turn')} disabled={disabled || busy}>End turn</button>
      </div>
      <form className="typed-form" onSubmit={send}>
        <label htmlFor="dm-input">What does your character do?</label>
        <textarea id="dm-input" rows="3" value={text} onChange={e => setText(e.target.value)} disabled={disabled || busy} placeholder="Talk to Sal, look around, go down to the cellar, attack the frog..." />
        {prompt && <div className="tiny">{prompt}</div>}
        <button type="submit" className="primary" disabled={disabled || busy || !text.trim()}>{busy ? 'The DM is responding…' : 'Send to Dungeon Master'}</button>
      </form>
    </section>
  );
}
