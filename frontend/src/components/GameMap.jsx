import { useEffect, useState } from 'react';

const CELL = 44;
const FEATURE_ICON = { chest: '🧰', door: '🚪', exit: '🪜', npc: '🧔', light_source: '🔥', lever: '🕹️', trap: '⚠️' };
const DEFAULT_LEGEND = { '.': 'floor', '#': 'wall', '~': 'difficult', D: 'door', W: 'water' };
const pretty = id => String(id).replaceAll('_', ' ');
const roomTitle = { cabin: 'The Cabin', demo_cellar: 'The Flooded Cellar' };

function verbsFor(feature) {
  if (feature.kind === 'npc') return ['examine'];
  if (feature.kind === 'exit') return ['open', 'examine'];
  if (feature.kind === 'door') {
    if (feature.state === 'open') return ['close', 'examine'];
    return feature.state === 'locked' ? ['unlock', 'open', 'force', 'examine'] : ['open', 'examine'];
  }
  if (feature.kind === 'chest') return feature.state === 'open' ? ['examine'] : ['open', 'examine'];
  return ['examine'];
}

// Enemies the player should not know about yet stay off the map.
export const isKnown = enemy => enemy.ai?.awake !== false;

export default function GameMap({ state, npcNames, reachable, disabled, selectedTarget, onSelectTarget, onActions, onSay }) {
  const [picked, setPicked] = useState(null); // { type: 'enemy' | 'feature' | 'ally', id }
  const map = state?.map;
  const room = state?.location?.room_id;
  useEffect(() => setPicked(null), [room, state?.session_id]);

  if (!map) {
    return <section className="panel map-panel"><div className="panel-top"><h2>Map</h2></div>
      <p className="empty">Start a campaign to see the map.</p></section>;
  }

  const legend = { ...DEFAULT_LEGEND, ...(map.legend || {}) };
  const reach = new Map((reachable || []).map(c => [`${c.x},${c.y}`, c.feet]));
  const features = (map.features || []).filter(f => f.state !== 'hidden');
  const enemies = (state.enemies || []).filter(e => e.alive && isKnown(e) && !(e.effects || []).some(x => x.name === 'Fled'));
  const party = (state.party || []).filter(p => p.alive);
  const player = party.find(p => p.controller === 'player');
  const activeId = state.combat?.initiative_order?.[state.combat.active_index]?.id;
  const at = (list, x, y) => list.find(i => i.position.x === x && i.position.y === y);
  const cellsAway = p => player ? Math.max(Math.abs(player.position.x - p.x), Math.abs(player.position.y - p.y)) : 0;
  const nameOf = f => npcNames?.[f.id] || pretty(f.id);

  function clickCell(x, y) {
    const enemy = at(enemies, x, y);
    const feature = at(features, x, y);
    const ally = at(party, x, y);
    if (enemy) { setPicked({ type: 'enemy', id: enemy.id }); onSelectTarget(enemy); return; }
    if (feature) { setPicked({ type: 'feature', id: feature.id }); return; }
    if (ally) { setPicked({ type: 'ally', id: ally.id }); return; }
    setPicked(null);
    if (!disabled && reach.has(`${x},${y}`)) onActions([{ type: 'move', to: { x, y } }], `Move to (${x}, ${y})`);
  }

  function attack(enemy) {
    const far = cellsAway(enemy.position) > 1;
    onActions([...(far ? [{ type: 'move', toward: enemy.id }] : []), { type: 'attack', target_id: enemy.id }], `Attack ${enemy.name}`);
  }

  const enemy = picked?.type === 'enemy' && enemies.find(e => e.id === picked.id);
  const feature = picked?.type === 'feature' && features.find(f => f.id === picked.id);
  const ally = picked?.type === 'ally' && party.find(p => p.id === picked.id);

  const cells = [];
  for (let y = 0; y < map.height; y++) {
    for (let x = 0; x < map.width; x++) {
      const kind = legend[map.terrain[y]?.[x]] || 'floor';
      const feet = reach.get(`${x},${y}`);
      const canMove = !disabled && feet != null;
      cells.push(
        <g key={`${x},${y}`} className={`cell cell-${kind} ${canMove ? 'cell-reach' : ''}`} onClick={() => clickCell(x, y)}>
          <title>{`(${x}, ${y}) ${kind}${canMove ? `, ${feet} ft away. Click to move here.` : ''}`}</title>
          <rect x={x * CELL} y={y * CELL} width={CELL} height={CELL} />
          {(kind === 'water' || kind === 'difficult') && <text x={(x + .5) * CELL} y={(y + .62) * CELL} className="cell-mark">{kind === 'water' ? '≈' : '∴'}</text>}
          {canMove && <rect className="reach-mark" x={x * CELL + 3} y={y * CELL + 3} width={CELL - 6} height={CELL - 6} rx="5" />}
        </g>);
    }
  }

  const token = (c, cls, label) => {
    const cx = (c.position.x + .5) * CELL, cy = (c.position.y + .5) * CELL;
    const pct = Math.max(0, c.hp / (c.max_hp || 1));
    return <g key={c.id} className={`token ${cls} ${c.id === activeId ? 'token-active' : ''} ${c.id === selectedTarget ? 'token-selected' : ''}`}
      role="button" tabIndex={0} aria-label={label}
      onClick={() => clickCell(c.position.x, c.position.y)}
      onKeyDown={e => { if (e.key === 'Enter') clickCell(c.position.x, c.position.y); }}>
      <title>{label}</title>
      <circle cx={cx} cy={cy - 2} r="15" />
      <text x={cx} y={cy + 3}>{c.name.split(' ').map(w => w[0]).join('').slice(0, 2)}</text>
      <rect className="hp-back" x={cx - 16} y={cy + 15} width="32" height="4" rx="2" />
      <rect className="hp-front" x={cx - 16} y={cy + 15} width={32 * pct} height="4" rx="2" />
    </g>;
  };

  return <section className="panel map-panel" aria-labelledby="map-title">
    <div className="panel-top"><span className="eyebrow">Where you are</span>
      <h2 id="map-title">{roomTitle[room] || pretty(room)}</h2>
      <p className="tiny">Click a green square to move. Click an enemy, person or object to see what you can do.</p>
    </div>
    <div className="map-scroll">
      <svg viewBox={`0 0 ${map.width * CELL} ${map.height * CELL}`} className="game-map" aria-label="Game map">
        {cells}
        {features.map(f => <g key={f.id} className={`feature ${picked?.id === f.id ? 'feature-picked' : ''}`}
          role="button" tabIndex={0} aria-label={nameOf(f)}
          onClick={() => clickCell(f.position.x, f.position.y)}
          onKeyDown={e => { if (e.key === 'Enter') clickCell(f.position.x, f.position.y); }}>
          <title>{`${nameOf(f)}${f.state ? ` (${f.state})` : ''}`}</title>
          <rect x={f.position.x * CELL + 3} y={f.position.y * CELL + 3} width={CELL - 6} height={CELL - 6} rx="6" />
          <text x={(f.position.x + .5) * CELL} y={(f.position.y + .66) * CELL}>{FEATURE_ICON[f.kind] || '❔'}</text>
        </g>)}
        {party.map(p => token(p, p.id === player?.id ? 'token-player' : 'token-ally', `${p.name}, ${p.hp} of ${p.max_hp} HP`))}
        {enemies.map(e => token(e, 'token-enemy', `Enemy: ${e.name}, ${e.hp} of ${e.max_hp} HP`))}
      </svg>
    </div>
    <div className="map-legend tiny">
      <span><i className="dot dot-player" />You</span><span><i className="dot dot-ally" />Ally</span><span><i className="dot dot-enemy" />Enemy</span>
      <span>≈ water</span><span>∴ rough ground</span><span>🧰 chest</span><span>🚪 door</span><span>🪜 way down</span>
    </div>
    {(enemy || feature || ally) && <div className="map-actions">
      {enemy && <><strong>{enemy.name}</strong><span className="tiny">{enemy.hp}/{enemy.max_hp} HP, {cellsAway(enemy.position) * 5} ft away</span>
        <button type="button" disabled={disabled} onClick={() => attack(enemy)}>Attack</button>
        <button type="button" disabled={disabled} onClick={() => onActions([{ type: 'move', toward: enemy.id }], `Move next to ${enemy.name}`)}>Move next to</button></>}
      {feature && <><strong>{nameOf(feature)}</strong>{feature.state && <span className="tiny">{feature.state}</span>}
        {feature.kind === 'npc' && <button type="button" className="primary" disabled={disabled}
          onClick={() => onSay(`"Hello, what is wrong here?" I ask ${nameOf(feature)}`)}>Talk</button>}
        {verbsFor(feature).map(v => <button type="button" key={v} disabled={disabled}
          onClick={() => onActions([{ type: 'interact', object_id: feature.id, verb: v }], `${v} the ${nameOf(feature)}`)}>{v === 'open' && feature.kind === 'exit' ? 'Go down' : v}</button>)}
        {feature.kind !== 'npc' && <button type="button" disabled={disabled}
          onClick={() => onActions([{ type: 'check', ability: 'int', skill: 'investigation', target_id: feature.id, intent: `study the ${nameOf(feature)}` }], `Investigate the ${nameOf(feature)}`)}>Investigate (roll)</button>}</>}
      {ally && <><strong>{ally.name}</strong><span className="tiny">{ally.hp}/{ally.max_hp} HP</span></>}
    </div>}
  </section>;
}
