import { useEffect, useRef, useState } from 'react';
import { api } from './services/api';
import StoryPanel from './components/StoryPanel';
import TurnTimeline from './components/TurnTimeline';
import CharacterBoard from './components/CharacterBoard';
import QuestPanel from './components/QuestPanel';
import ActionComposer from './components/ActionComposer';
import GameMap from './components/GameMap';
import CharacterSheet from './components/CharacterSheet';
import './App.css';

function toOptions(payload, keys) {
  const found = Array.isArray(payload) ? payload : keys.map(k => payload?.[k]).find(Array.isArray) || payload;
  if (Array.isArray(found)) return found.map(item => typeof item === 'string' ? { id: item, label: item } : {
    id: item.id ?? item.ref ?? item.character_id ?? item.room_id ?? item.key ?? item.name,
    label: item.name ?? item.title ?? item.label ?? item.id ?? item.ref ?? item.room_id,
  }).filter(item => item.id);
  if (found && typeof found === 'object') return Object.entries(found).map(([id, v]) => ({ id, label: typeof v === 'string' ? v : v?.name ?? v?.title ?? id }));
  return [];
}

function eventCards(events, nextId) {
  const cards = [];
  let current = null;
  for (const event of events) {
    const actorId = event.actor_id || current?.actor_id || '';
    if (!current || current.actor_id !== actorId || event.type === 'turn_start') {
      current = { localId: nextId(), actor_id: actorId, events: [], label: 'Action' };
      cards.push(current);
    }
    current.events.push(event);
  }
  return cards;
}

export default function App() {
  const [characters, setCharacters] = useState([]);
  const [characterId, setCharacterId] = useState('barbarian_orc_berserker');
  const [seed, setSeed] = useState('');
  const [game, setGame] = useState(null);
  const [messages, setMessages] = useState([]);
  const [turns, setTurns] = useState([]);
  const [selectedTarget, setSelectedTarget] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');
  const [dmInfo, setDmInfo] = useState(null);
  const [storyView, setStoryView] = useState(null);
  const [reachable, setReachable] = useState([]);
  const [sheetId, setSheetId] = useState(null);
  const [aiError, setAiError] = useState('');
  const id = useRef(0);
  const nextId = () => ++id.current;

  const player = game?.party?.find(c => c.controller === 'player');
  const activeId = game?.combat?.initiative_order?.[game.combat.active_index]?.id;
  const yourTurn = game?.mode !== 'combat' || activeId === player?.id;
  const canAct = !!game && !!player?.alive && yourTurn && !['victory', 'game_over'].includes(game.mode);

  useEffect(() => {
    api.characters().then(r => setCharacters(toOptions(r, ['characters', 'pregens']))).catch(e => setError(e.message));
  }, []);

  // squares the player can move to now, for the map
  useEffect(() => {
    if (!game?.session_id || !player?.id || !canAct) { setReachable([]); return undefined; }
    let stale = false;
    api.dmReachable(game.session_id, player.id).then(r => { if (!stale) setReachable(r); }).catch(() => { if (!stale) setReachable([]); });
    return () => { stale = true; };
  }, [game, player?.id, canAct]);

  const storyMessage = u => ({ id: nextId(), who: u.title || 'Dungeon Master', kind: u.kind || 'dm', text: u.text });

  async function newGame() {
    setBusy(true); setError(''); setFeedback('');
    try {
      if (seed !== '' && (!Number.isInteger(Number(seed)) || !Number.isSafeInteger(Number(seed)))) {
        throw new Error('Seed must be a whole number.');
      }
      const out = await api.dmStart(characterId, seed);
      if (!out.state?.session_id) throw new Error('The Dungeon Master did not return a valid game state.');
      setGame(out.state); setDmInfo(out); setStoryView(out.story_view); setSheetId(null);
      setTurns([]); setSelectedTarget('');
      setMessages((out.opening || []).map(storyMessage));
      setAiError(out.ai_error || '');
      if (out.llm_online) setFeedback(`AI Dungeon Master connected (${out.llm_provider}).`);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  const command = text => takeTurn(text, () => api.dmMessage(game.session_id, text));
  const clickActions = (actions, label) => takeTurn(label, () => api.dmAct(game.session_id, actions));

  async function takeTurn(text, send) {
    if (!canAct || busy || !game?.session_id) return;
    setBusy(true); setError(''); setFeedback('');
    const userMessage = { id: nextId(), who: 'You', kind: 'user', text };
    setMessages(old => [...old, userMessage]);
    try {
      const out = await send();
      if (out.state) setGame(out.state);
      if (out.story_view) setStoryView(out.story_view);
      setAiError(out.ai_error || '');
      const newMessages = [];
      if (out.question) newMessages.push({ id: nextId(), who: 'Dungeon Master', kind: 'question', text: out.question });
      for (const n of out.narrations || []) {
        if (n.text || n.dice?.length) newMessages.push({ id: nextId(), who: 'Dungeon Master', kind: 'dm', text: n.text || 'Dice rolled.', dice: n.dice || [] });
      }
      for (const npc of out.npc_lines || []) {
        newMessages.push({ id: nextId(), who: npc.speaker || 'NPC', kind: 'npc', text: npc.line || '' });
      }
      for (const u of out.story_updates || []) newMessages.push(storyMessage(u));
      if (out.rules_answer?.answer) newMessages.push({ id: nextId(), who: 'Rules', kind: 'rules', text: out.rules_answer.answer });
      if (newMessages.length) setMessages(old => [...old, ...newMessages].slice(-150));
      const events = out.new_events || [];
      if (events.length) setTurns(old => [...old, ...eventCards(events, nextId)].slice(-100));
      if (out.question) setFeedback('The Dungeon Master needs clarification.');
      else if (!events.length && !newMessages.length) setFeedback('Command processed. No new narration or events were returned.');
    } catch (e) {
      setError(e.message);
    } finally { setBusy(false); }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div><div className="eyebrow">2024 SRD 5.2.1 · STORY CAMPAIGN</div><h1>DND <span>Solo Play</span></h1><p className="tagline">Your story. One move at a time.</p></div>
        <div className="header-right"><span className="pill">{game?.mode?.replaceAll('_', ' ') || 'Not started'}</span>{game?.combat && <span className="round-pill">Round {game.combat.round}</span>}</div>
      </header>
      <div className="setup-bar">
        <label>Character<select value={characterId} onChange={e => setCharacterId(e.target.value)} disabled={busy}>{(characters.length ? characters : [{ id: characterId, label: characterId }]).map(o => <option value={o.id} key={o.id}>{o.label}</option>)}</select></label>
        <label>Seed (optional)<input type="number" step="1" placeholder="e.g. 11" value={seed} onChange={e => setSeed(e.target.value)} disabled={busy} /></label>
        <button className="primary" onClick={newGame} disabled={busy}>Start New Campaign</button>
        {game && <button type="button" onClick={() => setSheetId(player?.id)}>Character Sheets</button>}
      </div>
      {dmInfo && !dmInfo.llm_online && <div className="error-banner" role="alert">AI storytelling is off because no API key was found. Put your key in josh-llm-layer/.env, then click Start New Campaign. Until then, the game uses prewritten text.</div>}
      {aiError && <div className="error-banner" role="alert">The AI did not answer, so prewritten text was used for part of this turn. Reason: {aiError}</div>}
      {error && <div className="error-banner" role="alert">{error}</div>}
      {feedback && <div className="feedback" role="status">{feedback}</div>}
      <div className="dashboard">
        <div className="column-main">
          <GameMap state={game} npcNames={storyView?.npcs} reachable={reachable} disabled={!canAct || busy} selectedTarget={selectedTarget}
            onSelectTarget={c => setSelectedTarget(c.id)} onActions={clickActions} onSay={command} />
          <StoryPanel state={game} messages={messages} />
          <TurnTimeline state={game} turns={turns} />
        </div>
        <div className="column-side">
          <ActionComposer state={game} selectedTarget={selectedTarget} busy={busy} disabled={!canAct} onCommand={command} />
          <CharacterBoard state={game} selectedTarget={selectedTarget} onSelectTarget={c => setSelectedTarget(c.id)} onOpenSheet={c => setSheetId(c.id)} />
          <QuestPanel view={storyView} />
        </div>
      </div>
      {sheetId && <CharacterSheet key={sheetId} state={game} startId={sheetId} onClose={() => setSheetId(null)} />}
      <footer>The Python DM handles story, parsing and outcomes. The interface displays narration, state changes and the engine's recent events. Sessions are in memory until server restart.</footer>
    </div>
  );
}
