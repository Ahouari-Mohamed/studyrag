import {
  type ApiRequest,
  type ApiResponse,
  handleAuthSession,
  sendJson,
} from '../../src/server/authHelpers.js';

export default function handler(req: ApiRequest, res: ApiResponse) {
  if (req.method === 'OPTIONS') {
    res.statusCode = 204;
    res.end();
    return;
  }
  if (req.method && req.method !== 'GET') {
    sendJson(res, 405, { error: 'Method not allowed' });
    return;
  }
  handleAuthSession(req, res);
}
