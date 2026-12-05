import {
  type ApiRequest,
  type ApiResponse,
  sendJson,
} from '../src/server/authHelpers.js';
import { handleChatRequest } from '../src/server/chatHandler.js';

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
  await handleChatRequest(req, res);
}
