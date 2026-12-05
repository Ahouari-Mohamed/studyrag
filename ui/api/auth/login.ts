import {
  type ApiRequest,
  type ApiResponse,
  handleAuthLogin,
  sendJson,
} from '../../src/server/authHelpers.js';

export default async function handler(req: ApiRequest, res: ApiResponse) {
  if (req.method === 'OPTIONS') {
    res.statusCode = 204;
    res.end();
    return;
  }
  if (req.method !== 'POST') {
    sendJson(res, 405, { error: 'Method not allowed' });
    return;
  }
  await handleAuthLogin(req, res);
}
