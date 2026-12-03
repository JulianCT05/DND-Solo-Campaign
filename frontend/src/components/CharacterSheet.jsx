import { useEffect, useState } from 'react';
import { api } from '../services/api';

const signed = n => (n >= 0 ? `+${n}` : `${n}`);
const ABILITIES = { str: 'Strength', dex: 'Dexterity', con: 'Constitution', int: 'Intelligence', wis: 'Wisdom', cha: 'Charisma' };

function Features({ title, items }) {
  if (!items?.length) return null;
  return <div className="sheet-block"><h3>{title}</h3>
    {items.map(f => <p key={f.name}><strong>{f.name}.</strong> {f.description}</p>)}</div>;
}

export default function CharacterSheet({ state, startId, onClose }) {
  const party = state?.party || [];
  const [pickedId, setPickedId] = useState(startId || party[0]?.id);
  const [sheets, setSheets] = useState({});
  const [error, setError] = useState('');
  const live = party.find(p => p.id === pickedId) || party[0];
  const ref = live?.ref;
  const sheet = sheets[ref];

  useEffect(() => {
    if (!ref || sheet) return;
    api.sheet(ref).then(s => { setSheets(old => ({ ...old, [ref]: s })); setError(''); }).catch(e => setError(e.message));
  }, [ref, sheet]);

  useEffect(() => {
    const onKey = e => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  if (!live) return null;
  const items = (state.inventory || []).filter(i => i.owner_id === live.id && i.qty > 0);
  const profSaves = (sheet?.saving_throw_proficiencies || []).map(s => s.toLowerCase());
  const spells = sheet?.spellcasting;
  const casts = spells && spells.ability !== 'None';

  return <div className="sheet-backdrop" onClick={onClose}>
    <div className="sheet panel" role="dialog" aria-modal="true" aria-label={`${live.name}'s character sheet`} onClick={e => e.stopPropagation()}>
      <div className="sheet-tabs">
        {party.map(p => <button type="button" key={p.id} className={p.id === live.id ? 'primary' : ''} onClick={() => setPickedId(p.id)}>{p.name}{p.controller === 'player' ? ' (you)' : ''}</button>)}
        <button type="button" className="sheet-close" onClick={onClose} aria-label="Close character sheet">✕</button>
      </div>
      {error && <div className="error-banner" role="alert">{error}</div>}
      {!sheet ? !error && <p className="empty">Loading the sheet…</p> : <>
        <div className="sheet-head"><h2>{live.name}</h2>
          <p className="tiny">Level {sheet.level} {sheet.species} {sheet.class} ({sheet.subclass})</p></div>
        <div className="sheet-stats">
          <div><b>{live.hp}/{live.max_hp}</b><span>Hit points</span></div>
          {live.temp_hp > 0 && <div><b>{live.temp_hp}</b><span>Temporary HP</span></div>}
          <div><b>{sheet.ac}</b><span>Armor class</span></div>
          <div><b>{sheet.speed} ft</b><span>Speed</span></div>
          <div><b>{signed(sheet.initiative)}</b><span>Initiative</span></div>
          <div><b>{signed(sheet.proficiency_bonus)}</b><span>Proficiency</span></div>
          <div><b>{sheet.passive_perception}</b><span>Passive Perception</span></div>
        </div>
        <div className="sheet-abilities">
          {Object.entries(ABILITIES).map(([k, name]) => <div key={k}>
            <span>{name}</span><b>{signed(sheet.abilities[k].mod)}</b><small>score {sheet.abilities[k].score}</small>
            <small>save {signed(sheet.abilities[k].mod + (profSaves.includes(name.toLowerCase()) ? sheet.proficiency_bonus : 0))}</small>
          </div>)}
        </div>
        <div className="sheet-grid">
          <div className="sheet-block"><h3>Right now</h3>
            <p>Conditions: {[...(live.conditions || []), ...(live.effects || [])].map(c => c.name).join(', ') || 'none'}</p>
            {Object.entries(live.resources?.uses || {}).map(([k, u]) => <p key={k}>{k.replaceAll('_', ' ')}: {u.max - u.used} of {u.max} left</p>)}
            {Object.entries(live.resources?.spell_slots || {}).map(([k, u]) => <p key={k}>Level {k} spell slots: {u.max - u.used} of {u.max} left</p>)}
            <p>Hit dice left: {live.resources?.hit_dice_left}</p></div>
          <div className="sheet-block"><h3>Attacks</h3>
            {sheet.weapons.map(w => <p key={w.name}><strong>{w.name}</strong> {w.atk_bonus != null ? `${signed(w.atk_bonus)} to hit` : `DC ${w.dc}`}, {w.damage}{w.notes ? ` (${w.notes})` : ''}</p>)}</div>
          <div className="sheet-block"><h3>Skills (proficient)</h3><p>{sheet.skill_proficiencies.join(', ')}</p>
            <p><strong>Languages:</strong> {sheet.languages.join(', ')}</p></div>
          <div className="sheet-block"><h3>Items found and usable</h3>
            {items.length ? items.map(i => <p key={i.item}>{i.item} x{i.qty}</p>) : <p>None</p>}</div>
        </div>
        {casts && <div className="sheet-block"><h3>Spells</h3>
          <p>Save DC {spells.save_dc}, attack {signed(spells.attack_bonus)}</p>
          <p><strong>Cantrips:</strong> {spells.cantrips.join(', ')}</p>
          {Object.entries(spells.prepared_spells).map(([k, names]) => <p key={k}><strong>{k.replace('level_', 'Level ')}:</strong> {names.join(', ')}</p>)}</div>}
        <Features title="Class features" items={sheet.class_features} />
        <Features title="Species traits" items={sheet.species_traits} />
        <Features title="Feats" items={sheet.feats} />
        <div className="sheet-block"><h3>Starting equipment</h3><p>{sheet.equipment.join(', ')}</p></div>
      </>}
    </div>
  </div>;
}
