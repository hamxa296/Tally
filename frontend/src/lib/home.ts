import { api } from '../api/client';
import { useLoad } from './data';

/** Home and the menu in one request (GET /home), shown from the last visit while it loads (NFR-PRF-04). */
export const useHome = () => useLoad(api.home, [], 'home');
