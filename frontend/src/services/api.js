const BASE = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000';

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`${BASE}${path}`, {
      ...options,
      headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    });
  } catch {
    throw new Error(`Cannot reach Python at ${BASE}. Start FastAPI in another terminal.`);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof data.detail === 'string' ? data.detail : data.detail?.message || `HTTP ${response.status}`);
  }
  return data;
}

const dmPath = id => `/dm/games/${encodeURIComponent(id)}`;
export const api = {
  characters: () => request('/characters'),
  sheet: ref => request(`/characters/${encodeURIComponent(ref)}`),
  dmStart: (character, seed) => request('/dm/games', {
    method: 'POST',
    body: JSON.stringify({ character, ...(seed === '' || seed == null ? {} : { seed: Number(seed) }) }),
  }),
  dmState: id => request(dmPath(id)),
  dmReachable: (id, actorId) => request(`${dmPath(id)}/reachable?actor_id=${encodeURIComponent(actorId)}`),
  dmAct: (id, actions) => request(`${dmPath(id)}/act`, {
    method: 'POST',
    body: JSON.stringify({ actions }),
  }),
  dmMessage: (id, text) => request(`${dmPath(id)}/message`, {
    method: 'POST',
    body: JSON.stringify({ text }),
  }),
};
