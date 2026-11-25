import { api } from '../api/client';
import { seed, useLoad } from './data';

/** GET /home, which also carries the user's labels: they go into the labels cache so label chips
 * opened from Home show at once without asking for /labels again. */
export const loadHome = () => api.home().then((h) => { seed('labels', h.labels); return h; });

/** Home and the menu in one request (GET /home), shown from the last visit while it loads (NFR-PRF-04).
 * It carries labels too, so a label change reloads it. */
export const useHome = () => useLoad(loadHome, [], 'home', { on: ['data', 'labels'] });
